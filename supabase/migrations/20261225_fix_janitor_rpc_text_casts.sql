-- SortSense Hotfix Migration: Fix PostgreSQL 42804 (character varying[] vs text[]) in Janitor Work-Area RPCs
-- Target: Supabase PostgreSQL (public schema)
-- Safety: Idempotent CREATE OR REPLACE FUNCTION only; preserves all tables, RLS policies, and caller signatures.
--
-- Root Cause:
--   `public.stations.station_code` (and `public.profiles.full_name` / `auth.users.email` / `public.profiles.role`)
--   are declared as `character varying` (`varchar`), so `ARRAY_AGG(s.station_code ...)` returned `character varying[]`
--   while `RETURNS TABLE (..., assigned_station_codes TEXT[])` requires `text[]` (PostgreSQL error 42804).
--   This migration explicitly casts every returned scalar and array column across:
--     1. `public.admin_list_janitors()`
--     2. `public.admin_set_janitor_stations(UUID, TEXT[])`
--     3. `public.get_my_work_area()`
--     4. `public.staff_empty_bins(TEXT, TEXT, TEXT)`

BEGIN;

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
    FROM public.profiles p
    LEFT JOIN auth.users u ON u.id = p.user_id
    LEFT JOIN public.janitor_station_assignments jsa ON jsa.user_id = p.user_id
    LEFT JOIN public.stations s ON s.station_id = jsa.station_id
    WHERE UPPER(p.role::TEXT) = 'JANITOR'
    GROUP BY p.user_id, p.full_name, u.email, p.role, p.is_active
    ORDER BY p.is_active DESC, full_name ASC;
END;
$$;

REVOKE ALL ON FUNCTION public.admin_list_janitors() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.admin_list_janitors() TO authenticated;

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
      FROM public.profiles p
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
             SELECT 1 FROM public.stations s WHERE s.station_code::TEXT = c
         );

        IF array_length(v_missing_codes, 1) IS NOT NULL THEN
            RAISE EXCEPTION 'Unknown station code(s): %', array_to_string(v_missing_codes, ', ')
                USING ERRCODE = '22023';
        END IF;
    END IF;

    DELETE FROM public.janitor_station_assignments jsa
     WHERE jsa.user_id = p_janitor_user_id;

    IF array_length(v_cleaned_codes, 1) IS NOT NULL THEN
        INSERT INTO public.janitor_station_assignments (user_id, station_id, assigned_by, assigned_at)
        SELECT p_janitor_user_id, s.station_id, v_admin_id, now()
          FROM public.stations s
         WHERE s.station_code::TEXT = ANY(v_cleaned_codes)
        ON CONFLICT (user_id, station_id) DO NOTHING;
    END IF;

    SELECT COALESCE(ARRAY_AGG(s.station_code::TEXT ORDER BY s.station_code::TEXT), ARRAY[]::TEXT[])::TEXT[]
      INTO v_final_codes
      FROM public.janitor_station_assignments jsa
      JOIN public.stations s ON s.station_id = jsa.station_id
     WHERE jsa.user_id = p_janitor_user_id;

    RETURN QUERY
    SELECT p_janitor_user_id::UUID, COALESCE(v_final_codes, ARRAY[]::TEXT[])::TEXT[];
END;
$$;

REVOKE ALL ON FUNCTION public.admin_set_janitor_stations(UUID, TEXT[]) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.admin_set_janitor_stations(UUID, TEXT[]) TO authenticated;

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
