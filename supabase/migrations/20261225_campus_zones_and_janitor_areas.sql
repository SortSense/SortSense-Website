-- SortSense Database Migration: Campus Zones & Janitor Work-Area Assignments
-- Target: Supabase PostgreSQL (public schema)
-- Safety: Transaction-wrapped, idempotent, non-destructive, preserves all existing IDs, telemetry, and RLS policies.
--
-- Features enabled by this migration:
--   1. Adds `campus_zone` ('ON_CAMPUS' | 'OFF_CAMPUS') to `public.stations` (default 'ON_CAMPUS').
--   2. Creates `public.janitor_station_assignments` (many-to-many JANITOR <-> STATION mapping) with least-privilege RLS.
--   3. Updates `public.staff_empty_bins(...)` so JANITOR accounts:
--        - Can only empty their explicitly assigned stations when >= 1 assignment exists, OR
--        - Fall back to ON_CAMPUS stations only when they have 0 assignments (OFF_CAMPUS is always blocked unless explicitly assigned).
--      ADMIN accounts remain unrestricted across all active stations.
--   4. Adds narrowly scoped SECURITY DEFINER RPCs for ADMIN staff area management:
--        - `public.admin_list_janitors()`
--        - `public.admin_set_janitor_stations(UUID, TEXT[])`
--        - `public.get_my_work_area()`
--
-- Documented Rollback Procedure (execute manually only if reverting):
-- BEGIN;
-- REVOKE ALL ON FUNCTION public.admin_list_janitors() FROM authenticated;
-- REVOKE ALL ON FUNCTION public.admin_set_janitor_stations(UUID, TEXT[]) FROM authenticated;
-- REVOKE ALL ON FUNCTION public.get_my_work_area() FROM authenticated;
-- DROP FUNCTION IF EXISTS public.admin_list_janitors();
-- DROP FUNCTION IF EXISTS public.admin_set_janitor_stations(UUID, TEXT[]);
-- DROP FUNCTION IF EXISTS public.get_my_work_area();
-- DROP TABLE IF EXISTS public.janitor_station_assignments;
-- DROP INDEX IF EXISTS public.idx_stations_campus_zone;
-- ALTER TABLE public.stations DROP CONSTRAINT IF EXISTS chk_stations_campus_zone;
-- ALTER TABLE public.stations DROP COLUMN IF EXISTS campus_zone;
-- COMMIT;

BEGIN;

-- 1. Add campus_zone tag to public.stations (defaults all existing stations to ON_CAMPUS)
ALTER TABLE public.stations
    ADD COLUMN IF NOT EXISTS campus_zone TEXT NOT NULL DEFAULT 'ON_CAMPUS';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
          FROM pg_constraint
         WHERE conname = 'chk_stations_campus_zone'
           AND conrelid = 'public.stations'::regclass
    ) THEN
        ALTER TABLE public.stations
            ADD CONSTRAINT chk_stations_campus_zone
            CHECK (campus_zone IN ('ON_CAMPUS', 'OFF_CAMPUS'));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_stations_campus_zone
    ON public.stations(campus_zone);

-- 2. Create public.janitor_station_assignments join table
CREATE TABLE IF NOT EXISTS public.janitor_station_assignments (
    user_id UUID NOT NULL REFERENCES public.profiles(user_id) ON DELETE CASCADE,
    station_id UUID NOT NULL REFERENCES public.stations(station_id) ON DELETE CASCADE,
    assigned_by UUID REFERENCES public.profiles(user_id) ON DELETE SET NULL,
    assigned_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, station_id)
);

CREATE INDEX IF NOT EXISTS idx_janitor_station_assignments_user_id
    ON public.janitor_station_assignments(user_id);

CREATE INDEX IF NOT EXISTS idx_janitor_station_assignments_station_id
    ON public.janitor_station_assignments(station_id);

-- 3. Enable RLS and least-privilege policies on janitor_station_assignments
ALTER TABLE public.janitor_station_assignments ENABLE ROW LEVEL SECURITY;

GRANT SELECT ON public.janitor_station_assignments TO authenticated;
GRANT INSERT, UPDATE, DELETE ON public.janitor_station_assignments TO authenticated;

DROP POLICY IF EXISTS "Janitors can read own station assignments" ON public.janitor_station_assignments;
CREATE POLICY "Janitors can read own station assignments"
    ON public.janitor_station_assignments
    FOR SELECT
    TO authenticated
    USING (user_id = auth.uid());

DROP POLICY IF EXISTS "Admins can manage all janitor station assignments" ON public.janitor_station_assignments;
CREATE POLICY "Admins can manage all janitor station assignments"
    ON public.janitor_station_assignments
    FOR ALL
    TO authenticated
    USING (public.is_admin())
    WITH CHECK (public.is_admin());

-- 4. Update public.staff_empty_bins RPC to enforce janitor work-area restrictions
CREATE OR REPLACE FUNCTION public.staff_empty_bins(
    p_station_code TEXT,
    p_compartment TEXT DEFAULT 'all',
    p_notes TEXT DEFAULT NULL
)
RETURNS TABLE (
    station_code TEXT,
    compartment TEXT,
    emptied_count INTEGER,
    emptied_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
#variable_conflict use_column
DECLARE
    v_user_id UUID := auth.uid();
    v_role TEXT;
    v_is_active BOOLEAN;
    v_station_id UUID;
    v_station_active BOOLEAN;
    v_campus_zone TEXT;
    v_has_custom_assignments BOOLEAN := false;
    v_is_assigned BOOLEAN := false;
    v_now TIMESTAMPTZ := now();
    v_count INTEGER := 0;
    v_bin RECORD;
    v_before NUMERIC;
BEGIN
    IF v_user_id IS NULL THEN
        RAISE EXCEPTION 'Authentication required to empty bins'
            USING ERRCODE = '42501';
    END IF;

    SELECT UPPER(p.role), p.is_active
      INTO v_role, v_is_active
      FROM public.profiles p
     WHERE p.user_id = v_user_id;

    IF NOT FOUND OR NOT COALESCE(v_is_active, false) OR v_role NOT IN ('ADMIN', 'JANITOR') THEN
        RAISE EXCEPTION 'Active ADMIN or JANITOR role required to empty bins'
            USING ERRCODE = '42501';
    END IF;

    IF p_station_code IS NULL OR btrim(p_station_code) = '' THEN
        RAISE EXCEPTION 'p_station_code is required'
            USING ERRCODE = '22023';
    END IF;

    IF p_compartment IS NULL OR lower(btrim(p_compartment)) NOT IN ('all', 'plastic', 'paper', 'metal', 'general') THEN
        RAISE EXCEPTION 'Invalid compartment %. Must be all, plastic, paper, metal, or general', p_compartment
            USING ERRCODE = '22023';
    END IF;

    SELECT s.station_id, s.is_active, COALESCE(s.campus_zone::TEXT, 'ON_CAMPUS')
      INTO v_station_id, v_station_active, v_campus_zone
      FROM public.stations s
     WHERE s.station_code::TEXT = btrim(p_station_code);

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Station % not found', p_station_code
            USING ERRCODE = 'P0002';
    END IF;

    IF NOT v_station_active THEN
        RAISE EXCEPTION 'Station % is inactive', p_station_code
            USING ERRCODE = '23514';
    END IF;

    -- Enforce work-area restriction for JANITOR accounts
    IF v_role = 'JANITOR' THEN
        SELECT EXISTS (
            SELECT 1
              FROM public.janitor_station_assignments jsa
             WHERE jsa.user_id = v_user_id
        ) INTO v_has_custom_assignments;

        IF v_has_custom_assignments THEN
            SELECT EXISTS (
                SELECT 1
                  FROM public.janitor_station_assignments jsa
                 WHERE jsa.user_id = v_user_id
                   AND jsa.station_id = v_station_id
            ) INTO v_is_assigned;

            IF NOT v_is_assigned THEN
                RAISE EXCEPTION 'Station % is outside your assigned work area', p_station_code
                    USING ERRCODE = '42501';
            END IF;
        ELSE
            IF UPPER(v_campus_zone) <> 'ON_CAMPUS' THEN
                RAISE EXCEPTION 'Off-campus station % requires explicit admin work-area assignment', p_station_code
                    USING ERRCODE = '42501';
            END IF;
        END IF;
    END IF;

    FOR v_bin IN
        SELECT b.bin_id
          FROM public.bins b
          JOIN public.disposal_areas da ON da.area_id = b.area_id
          JOIN public.floors fl ON fl.floor_id = da.floor_id
          JOIN public.waste_categories wc ON wc.category_id = b.category_id
         WHERE b.station_id = v_station_id
           AND b.is_active = true
           AND da.is_active = true
           AND fl.is_active = true
           AND wc.is_active = true
           AND (
               lower(btrim(p_compartment)) = 'all'
               OR (lower(btrim(p_compartment)) = 'plastic' AND lower(wc.category_name) LIKE 'plastic%')
               OR (lower(btrim(p_compartment)) = 'paper' AND lower(wc.category_name) LIKE 'paper%')
               OR (lower(btrim(p_compartment)) = 'metal' AND lower(wc.category_name) LIKE 'metal%')
               OR (lower(btrim(p_compartment)) = 'general' AND lower(wc.category_name) LIKE 'general%')
           )
         ORDER BY b.bin_id
           FOR UPDATE OF b
    LOOP
        SELECT bs.fill_percentage
          INTO v_before
          FROM public.bin_status bs
         WHERE bs.bin_id = v_bin.bin_id
           FOR UPDATE;

        INSERT INTO public.bin_emptying_events (
            bin_id,
            emptied_by,
            fill_percentage_before,
            emptied_at,
            notes
        )
        VALUES (
            v_bin.bin_id,
            v_user_id,
            CASE WHEN v_before IS NOT NULL AND v_before >= 0 AND v_before <= 100 THEN v_before ELSE NULL END,
            v_now,
            NULLIF(btrim(COALESCE(p_notes, '')), '')
        );

        INSERT INTO public.bin_status (
            bin_id,
            fill_percentage,
            operational_status,
            measured_at,
            updated_at
        )
        VALUES (
            v_bin.bin_id,
            0.0,
            'NORMAL',
            v_now,
            v_now
        )
        ON CONFLICT (bin_id) DO UPDATE
        SET fill_percentage = 0.0,
            operational_status = 'NORMAL',
            measured_at = EXCLUDED.measured_at,
            updated_at = EXCLUDED.updated_at;

        v_count := v_count + 1;
    END LOOP;

    IF v_count = 0 THEN
        RAISE EXCEPTION 'No active % bins found for station %', p_compartment, p_station_code
            USING ERRCODE = 'P0002';
    END IF;

    RETURN QUERY
    SELECT
        btrim(p_station_code)::TEXT,
        lower(btrim(p_compartment))::TEXT,
        v_count::INTEGER,
        v_now::TIMESTAMPTZ;
END;
$$;

REVOKE ALL ON FUNCTION public.staff_empty_bins(TEXT, TEXT, TEXT) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.staff_empty_bins(TEXT, TEXT, TEXT) TO authenticated;

-- 5. ADMIN RPC: List all janitor profiles with their assigned station codes
CREATE OR REPLACE FUNCTION public.admin_list_janitors()
RETURNS TABLE (
    user_id UUID,
    full_name TEXT,
    email TEXT,
    role TEXT,
    is_active BOOLEAN,
    assigned_station_codes TEXT[]
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
#variable_conflict use_column
BEGIN
    IF NOT public.is_admin() THEN
        RAISE EXCEPTION 'Active ADMIN role required to list janitor work areas'
            USING ERRCODE = '42501';
    END IF;

    RETURN QUERY
    SELECT
        p.user_id::UUID AS user_id,
        COALESCE(
            NULLIF(btrim(p.full_name::TEXT), ''),
            NULLIF(split_part(COALESCE(u.email::TEXT, ''), '@', 1), ''),
            'Campus Janitor'
        )::TEXT AS full_name,
        COALESCE(u.email::TEXT, '')::TEXT AS email,
        UPPER(p.role::TEXT)::TEXT AS role,
        COALESCE(p.is_active, false)::BOOLEAN AS is_active,
        COALESCE(
            ARRAY_AGG(s.station_code::TEXT ORDER BY s.station_code::TEXT)
                FILTER (WHERE s.station_code IS NOT NULL),
            ARRAY[]::TEXT[]
        )::TEXT[] AS assigned_station_codes
    FROM public.profiles AS p
    LEFT JOIN auth.users AS u ON u.id = p.user_id
    LEFT JOIN public.janitor_station_assignments AS jsa ON jsa.user_id = p.user_id
    LEFT JOIN public.stations AS s ON s.station_id = jsa.station_id
    WHERE UPPER(p.role::TEXT) = 'JANITOR'
    GROUP BY p.user_id, p.full_name, u.email, p.role, p.is_active
    ORDER BY 5 DESC, 2 ASC;
END;
$$;

REVOKE ALL ON FUNCTION public.admin_list_janitors() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.admin_list_janitors() TO authenticated;

-- 6. ADMIN RPC: Atomically replace a janitor's assigned station codes
CREATE OR REPLACE FUNCTION public.admin_set_janitor_stations(
    p_janitor_user_id UUID,
    p_station_codes TEXT[]
)
RETURNS TABLE (
    user_id UUID,
    assigned_station_codes TEXT[]
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
#variable_conflict use_column
DECLARE
    v_admin_id UUID := auth.uid();
    v_target_role TEXT;
    v_cleaned_codes TEXT[];
    v_missing_codes TEXT[];
    v_final_codes TEXT[];
BEGIN
    IF NOT public.is_admin() THEN
        RAISE EXCEPTION 'Active ADMIN role required to assign janitor work areas'
            USING ERRCODE = '42501';
    END IF;

    SELECT UPPER(p.role::TEXT)
      INTO v_target_role
      FROM public.profiles AS p
     WHERE p.user_id = p_janitor_user_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Staff user % not found', p_janitor_user_id
            USING ERRCODE = 'P0002';
    END IF;

    IF v_target_role <> 'JANITOR' THEN
        RAISE EXCEPTION 'Work-area station assignments apply only to JANITOR accounts (got %)', v_target_role
            USING ERRCODE = '22023';
    END IF;

    SELECT COALESCE(ARRAY_AGG(DISTINCT btrim(code)::TEXT), ARRAY[]::TEXT[])::TEXT[]
      INTO v_cleaned_codes
      FROM unnest(COALESCE(p_station_codes, ARRAY[]::TEXT[])) AS code
     WHERE NULLIF(btrim(code), '') IS NOT NULL;

    IF array_length(v_cleaned_codes, 1) IS NOT NULL THEN
        SELECT ARRAY_AGG(c::TEXT)::TEXT[]
          INTO v_missing_codes
          FROM unnest(v_cleaned_codes) AS c
         WHERE NOT EXISTS (
             SELECT 1 FROM public.stations AS s WHERE s.station_code::TEXT = c
         );

        IF array_length(v_missing_codes, 1) IS NOT NULL THEN
            RAISE EXCEPTION 'Unknown station code(s): %', array_to_string(v_missing_codes, ', ')
                USING ERRCODE = '22023';
        END IF;
    END IF;

    DELETE FROM public.janitor_station_assignments AS jsa
     WHERE jsa.user_id = p_janitor_user_id;

    IF array_length(v_cleaned_codes, 1) IS NOT NULL THEN
        INSERT INTO public.janitor_station_assignments (
            user_id,
            station_id,
            assigned_by,
            assigned_at
        )
        SELECT DISTINCT
            p_janitor_user_id,
            s.station_id,
            v_admin_id,
            now()
          FROM public.stations AS s
         WHERE s.station_code::TEXT = ANY(v_cleaned_codes)
           AND NOT EXISTS (
               SELECT 1
                 FROM public.janitor_station_assignments AS existing
                WHERE existing.user_id = p_janitor_user_id
                  AND existing.station_id = s.station_id
           );
    END IF;

    SELECT COALESCE(ARRAY_AGG(s.station_code::TEXT ORDER BY s.station_code::TEXT), ARRAY[]::TEXT[])::TEXT[]
      INTO v_final_codes
      FROM public.janitor_station_assignments AS jsa
      JOIN public.stations AS s ON s.station_id = jsa.station_id
     WHERE jsa.user_id = p_janitor_user_id;

    RETURN QUERY
    SELECT p_janitor_user_id::UUID, COALESCE(v_final_codes, ARRAY[]::TEXT[])::TEXT[];
END;
$$;

REVOKE ALL ON FUNCTION public.admin_set_janitor_stations(UUID, TEXT[]) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.admin_set_janitor_stations(UUID, TEXT[]) TO authenticated;

-- 7. Staff RPC: Read caller's own work-area policy and assigned station codes
CREATE OR REPLACE FUNCTION public.get_my_work_area()
RETURNS TABLE (
    role TEXT,
    assignment_mode TEXT,
    assigned_station_codes TEXT[]
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
#variable_conflict use_column
DECLARE
    v_user_id UUID := auth.uid();
    v_role TEXT;
    v_is_active BOOLEAN;
    v_codes TEXT[];
BEGIN
    IF v_user_id IS NULL THEN
        RAISE EXCEPTION 'Authentication required'
            USING ERRCODE = '42501';
    END IF;

    SELECT UPPER(p.role::TEXT), COALESCE(p.is_active, false)
      INTO v_role, v_is_active
      FROM public.profiles p
     WHERE p.user_id = v_user_id;

    IF NOT FOUND OR NOT v_is_active OR v_role NOT IN ('ADMIN', 'JANITOR') THEN
        RAISE EXCEPTION 'Active ADMIN or JANITOR role required'
            USING ERRCODE = '42501';
    END IF;

    IF v_role = 'ADMIN' THEN
        RETURN QUERY SELECT v_role::TEXT, 'ALL_STATIONS'::TEXT, ARRAY[]::TEXT[];
        RETURN;
    END IF;

    SELECT COALESCE(ARRAY_AGG(s.station_code::TEXT ORDER BY s.station_code::TEXT), ARRAY[]::TEXT[])::TEXT[]
      INTO v_codes
      FROM public.janitor_station_assignments jsa
      JOIN public.stations s ON s.station_id = jsa.station_id
     WHERE jsa.user_id = v_user_id;

    IF array_length(v_codes, 1) IS NOT NULL THEN
        RETURN QUERY SELECT v_role::TEXT, 'CUSTOM'::TEXT, COALESCE(v_codes, ARRAY[]::TEXT[])::TEXT[];
    ELSE
        RETURN QUERY SELECT v_role::TEXT, 'ON_CAMPUS_DEFAULT'::TEXT, ARRAY[]::TEXT[];
    END IF;
END;
$$;

REVOKE ALL ON FUNCTION public.get_my_work_area() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.get_my_work_area() TO authenticated;

COMMIT;
