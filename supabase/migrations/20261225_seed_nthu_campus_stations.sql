-- SortSense Seed Migration: NTHU Campus Trash & Recycling Stations (22 Stations)
-- Adapted to live Supabase schema:
--   public.waste_categories (category_id, category_name, description, indicator_color, is_active)
--   public.locations        (location_id, location_name, description, latitude, longitude, is_active)
--   public.stations         (station_id, location_id, station_code, station_name, campus_zone, is_active)
--   public.floors           (floor_id, station_id, floor_name, floor_order, is_active)
--   public.disposal_areas   (area_id, floor_id, area_name, description, is_active)
--   public.bins             (bin_id, station_id, area_id, category_id, capacity_liters, is_active)
-- Notes:
--   - `campus_zone` uses 'ON_CAMPUS' (required by chk_stations_campus_zone).
--   - 'Cans/Metal' maps to existing canonical category 'Metal'; 'Kitchen Waste' & 'Glass' are ensured in waste_categories.
--   - Upgrades legacy station-wide UNIQUE (station_id, category_id) on public.bins (if present) to per-area UNIQUE (area_id, category_id)
--     so multi-area / multi-floor dormitory stations can hold bins of the same category in different disposal areas.
--   - Fully idempotent: skips existing station_codes (`ON CONFLICT (station_code) DO NOTHING`) without creating orphan locations.

BEGIN;

-- 1. Upgrade legacy bins UNIQUE(station_id, category_id) to per-area UNIQUE(area_id, category_id) if still present
DO $$
DECLARE
    v_con TEXT;
BEGIN
    FOR v_con IN
        SELECT c.conname
          FROM pg_constraint c
         WHERE c.conrelid = 'public.bins'::regclass
           AND c.contype = 'u'
           AND (
               SELECT array_agg(a.attname::TEXT ORDER BY a.attname::TEXT)
                 FROM unnest(c.conkey) AS k(attnum)
                 JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum
           ) = ARRAY['category_id', 'station_id']
    LOOP
        EXECUTE format('ALTER TABLE public.bins DROP CONSTRAINT %I', v_con);
    END LOOP;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_bins_area_category
    ON public.bins(area_id, category_id)
    WHERE area_id IS NOT NULL;

-- 2. Ensure required waste categories exist (Plastic, Paper, Metal, General Waste, Kitchen Waste, Glass)
INSERT INTO public.waste_categories (category_name, description, indicator_color, is_active)
SELECT v.name, v.descr, v.color, true
  FROM (VALUES
      ('Plastic',       'Recyclable plastic bottles and containers',         '#3B82F6'),
      ('Paper',         'Clean paper, cartons, and flattened cardboard',     '#F59E0B'),
      ('Metal',         'Aluminum cans, tin cans, and metal containers',     '#94A3B8'),
      ('General Waste', 'Non-recyclable general campus waste',               '#64748B'),
      ('Kitchen Waste', 'Food scraps and organic compostable kitchen waste', '#22C55E'),
      ('Glass',         'Rinsed glass bottles and jars',                     '#06B6D4')
  ) AS v(name, descr, color)
 WHERE NOT EXISTS (
     SELECT 1 FROM public.waste_categories wc WHERE lower(wc.category_name) = lower(v.name)
 );

-- 3. Idempotently seed all 22 documented NTHU campus stations + floors + disposal areas + 60L bins
DO $$
DECLARE
    v_cat_general UUID;
    v_cat_kitchen UUID;
    v_cat_plastic UUID;
    v_cat_paper   UUID;
    v_cat_metal   UUID;
    v_cat_glass   UUID;
    v_loc_id      UUID;
    v_station_id  UUID;
    v_floor_id    UUID;
    v_area_id     UUID;
    v_st          JSONB;
    v_fl          JSONB;
    v_ar          JSONB;
    v_cat_key     TEXT;
    v_cat_id      UUID;
    v_stations    JSONB := $json$[
      {"code":"ST-CHEM-ENG2","name":"Chemistry & Engineering II Station","loc":"Side entrance between Chemistry Building & Mechanical/Automation Building","lat":24.796503,"lng":120.995675,"desc":"Shared garbage & recycling collection stop serving Chemistry Building (化學館) and Automation/Power Mechanical Building (動化館).","floors":[{"label":"1F","ord":1,"areas":[{"name":"Side Entrance Collection Point","desc":"Outdoor shared waste & recycling point","bins":["general","plastic","paper","metal","glass"]}]}]},
      {"code":"ST-ENG1","name":"Engineering Building I Station","loc":"Right side entrance of Engineering Building I (工一館右側門旁)","lat":24.795040,"lng":120.996460,"desc":"Serves R&D Building, Innovation Incubation Center, and Engineering Building I.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Right Side Entrance","desc":"Outdoor shared bin & truck stop","bins":["general","plastic","paper","metal"]}]}]},
      {"code":"ST-WANGHONG-HUB","name":"Wanghong & General Buildings Hub","loc":"Collection point near Wanghong Hall / General Building I & III","lat":24.795320,"lng":120.994350,"desc":"High-traffic shared collection point serving Wanghong Hall (Main Library), Medical Assistance Building, Chemical Engineering, Education Building, and General Buildings I & III.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Outdoor Shared Waste Hub","desc":"High-capacity central campus drop-off","bins":["general","plastic","paper","metal","glass"]}]}]},
      {"code":"ST-MAT-SCI","name":"Materials Science Station","loc":"Open area next to Guest House II (第二招待所旁空地)","lat":24.796810,"lng":120.991240,"desc":"Serves Materials Science & Technology Building, Materials Lab, Guest House II, and Alloy Steel Plant.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Open Lot Beside Guest House II","desc":null,"bins":["general","plastic","paper","metal"]}]}]},
      {"code":"ST-ESS-GREEN","name":"ESS & Green Energy Station","loc":"Between Old ESS Building & Green Energy Building","lat":24.790846,"lng":120.991150,"desc":"Serves Old Engineering & System Science Building and Green Energy Building.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Courtyard Between Buildings","desc":null,"bins":["general","plastic","paper","metal"]}]}]},
      {"code":"ST-DORM-YI","name":"Yi Dorm","loc":"Eastern-side entrance 1F (near Service Center Area 2)","lat":24.791026,"lng":120.993994,"desc":"Garbage truck pickup at Cheng Dorm parking lot.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Eastern-side Entrance","desc":"Near Service Center Area 2","bins":["general","kitchen","plastic","paper","metal","glass"]}]}]},
      {"code":"ST-DORM-CHING","name":"Ching Dorm","loc":"AB & DE Buildings Basement Staircases","lat":24.791151,"lng":120.993231,"desc":"Multi-area dorm station. Truck stops at Hsin/Ching parking lot and behind Ching Dorm.","floors":[{"label":"B1","ord":0,"areas":[{"name":"AB Building Basement Staircase","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]},{"name":"DE Building Basement Staircase","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]}]}]},
      {"code":"ST-DORM-HSIN","name":"Hsin Dorm","loc":"1F Back Entrance","lat":24.791664,"lng":120.992976,"desc":"Truck pickup at parking lot near Hsin & Ching Dorms.","floors":[{"label":"1F","ord":1,"areas":[{"name":"1F Back Entrance","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]}]}]},
      {"code":"ST-DORM-SHAN","name":"Shan Dorm","loc":"1F Staircase & Clothes Drying Yard","lat":24.792115,"lng":120.993587,"desc":"Multi-area station. Truck pickup at lane behind Office of Student Housing.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Right Side of 1F Staircase","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]},{"name":"Clothes Drying Yard","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]}]}]},
      {"code":"ST-DORM-MING-PING","name":"Ming & Ping Dorm","loc":"Laundry Room, 2F Stair & 3F Rear Balcony","lat":24.792613,"lng":120.993244,"desc":"Multi-floor dormitory station serving Ming and Ping Dorms.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Laundry Room","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]}]},{"label":"2F","ord":2,"areas":[{"name":"Middle Staircase (Ming Dorm)","desc":null,"bins":["general","plastic","paper","metal"]}]},{"label":"3F","ord":3,"areas":[{"name":"Rear Balcony (Ming Dorm)","desc":null,"bins":["general","plastic","paper","metal"]}]}]},
      {"code":"ST-DORM-CHENG","name":"Cheng Dorm","loc":"Main Gate 1F","lat":24.791313,"lng":120.994046,"desc":"Truck pickup at Cheng Dorm parking lot.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Near Main Gate","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]}]}]},
      {"code":"ST-DORM-HUA","name":"Hua Dorm","loc":"Main Gate, Central Stairway & Right Side Door","lat":24.791719,"lng":120.994172,"desc":"Multi-area station. Kitchen waste bin specifically located at right side door.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Outside Main Gate","desc":null,"bins":["general","plastic","paper","metal","glass"]},{"name":"Near Central Stairway","desc":null,"bins":["general","plastic","paper","metal"]},{"name":"Right Side Door","desc":"Kitchen waste bin","bins":["kitchen"]}]}]},
      {"code":"ST-DORM-SHIUE","name":"Shiue Dorm","loc":"Building D Basement & Technical Room","lat":24.789972,"lng":120.993237,"desc":"Multi-area station. Truck pickup behind Ching Dorm.","floors":[{"label":"B1","ord":0,"areas":[{"name":"Under Basement Staircase (Building D)","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]},{"name":"Near Technical Room","desc":null,"bins":["general","plastic","paper","metal"]}]}]},
      {"code":"ST-DORM-HUNG","name":"Hung Dorm","loc":"Outside Gallery near Laundry Room","lat":24.790461,"lng":120.993833,"desc":"Truck pickup in front of Hung Dorm.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Outside Gallery (near Laundry Room)","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]}]}]},
      {"code":"ST-DORM-LI","name":"Li Dorm","loc":"Back Door Stairway & Outside Back Door","lat":24.791089,"lng":120.995414,"desc":"Multi-area station. Truck pickup in front of Li Dorm.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Under Stairway at Back Door","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]},{"name":"Outside Back Door","desc":null,"bins":["general","plastic","paper","metal"]}]}]},
      {"code":"ST-DORM-JEN","name":"Jen Dorm","loc":"Outside the Kitchen","lat":24.791426,"lng":120.995807,"desc":"Truck pickup in front of Li Dorm.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Outside the Kitchen","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]}]}]},
      {"code":"ST-DORM-SHYR","name":"Shyr Dorm","loc":"Outside the Laundry Room","lat":24.791481,"lng":120.995201,"desc":"Truck pickup in front of Li Dorm.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Outside the Laundry Room","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]}]}]},
      {"code":"ST-DORM-SHINN","name":"Shinn Dorm","loc":"Building A Front Gate & Back Bicycle Shed","lat":24.791140,"lng":120.995830,"desc":"Multi-area station. Truck pickup behind Shuo Dorm.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Outside Front Gate (Building A)","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]},{"name":"Bicycle Shed near Back Entrance (Building A)","desc":null,"bins":["general","plastic","paper","metal"]}]}]},
      {"code":"ST-DORM-SHUO","name":"Shuo Dorm","loc":"Left & Right Sides of Main Gate","lat":24.791126,"lng":120.996930,"desc":"Multi-area station. Truck pickup behind Shuo Dorm.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Left Outside of Main Gate","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]},{"name":"Right Side of Main Gate Entrance","desc":null,"bins":["general","plastic","paper","metal"]}]}]},
      {"code":"ST-DORM-RU","name":"Ru Dorm","loc":"Near Technical Room","lat":24.790577,"lng":120.994625,"desc":"Truck pickup in front of Hung Dorm.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Near Technical Room","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]}]}]},
      {"code":"ST-DORM-YA-JING-HUEI","name":"Ya, Jing & Huei Dorms","loc":"Shared Stairway & Individual Dorm Entrances","lat":24.792462,"lng":120.991469,"desc":"Multi-area station covering Ya, Jing, and Huei Dorms.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Ya Dorm","desc":"Near Dorm Ya & stairway leading to Jing","bins":["general","kitchen","plastic","paper","metal","glass"]},{"name":"Jing Dorm","desc":"Side door & stairway side","bins":["general","kitchen","plastic","paper","metal","glass"]},{"name":"Huei Dorm","desc":"Left side staircase of main gate","bins":["general","kitchen","plastic","paper","metal","glass"]}]}]},
      {"code":"ST-DORM-WEN","name":"Wen Dorm","loc":"Near Main Gate","lat":24.792064,"lng":120.990884,"desc":"Truck pickup in front of Wen Dorm.","floors":[{"label":"1F","ord":1,"areas":[{"name":"Near Main Gate","desc":null,"bins":["general","kitchen","plastic","paper","metal","glass"]}]}]}
    ]$json$::JSONB;
BEGIN
    SELECT category_id INTO v_cat_general FROM public.waste_categories WHERE lower(category_name) LIKE 'general%' LIMIT 1;
    SELECT category_id INTO v_cat_kitchen FROM public.waste_categories WHERE lower(category_name) LIKE 'kitchen%' LIMIT 1;
    SELECT category_id INTO v_cat_plastic FROM public.waste_categories WHERE lower(category_name) LIKE 'plastic%' LIMIT 1;
    SELECT category_id INTO v_cat_paper   FROM public.waste_categories WHERE lower(category_name) LIKE 'paper%'   LIMIT 1;
    SELECT category_id INTO v_cat_metal   FROM public.waste_categories WHERE lower(category_name) LIKE 'metal%' OR lower(category_name) LIKE 'cans%' LIMIT 1;
    SELECT category_id INTO v_cat_glass   FROM public.waste_categories WHERE lower(category_name) LIKE 'glass%'   LIMIT 1;

    FOR v_st IN SELECT * FROM jsonb_array_elements(v_stations) LOOP
        -- Skip cleanly if station_code already exists (prevents orphan location rows on re-run)
        IF EXISTS (SELECT 1 FROM public.stations s WHERE s.station_code::TEXT = v_st->>'code') THEN
            CONTINUE;
        END IF;

        INSERT INTO public.locations (location_name, description, latitude, longitude, is_active)
        VALUES (v_st->>'loc', v_st->>'desc', (v_st->>'lat')::NUMERIC, (v_st->>'lng')::NUMERIC, true)
        RETURNING location_id INTO v_loc_id;

        INSERT INTO public.stations (location_id, station_code, station_name, campus_zone, is_active)
        VALUES (v_loc_id, v_st->>'code', v_st->>'name', 'ON_CAMPUS', true)
        ON CONFLICT (station_code) DO NOTHING
        RETURNING station_id INTO v_station_id;

        IF v_station_id IS NULL THEN
            DELETE FROM public.locations WHERE location_id = v_loc_id;
            CONTINUE;
        END IF;

        FOR v_fl IN SELECT * FROM jsonb_array_elements(v_st->'floors') LOOP
            INSERT INTO public.floors (station_id, floor_name, floor_order, is_active)
            VALUES (v_station_id, v_fl->>'label', (v_fl->>'ord')::INTEGER, true)
            ON CONFLICT (station_id, (lower(floor_name))) DO NOTHING
            RETURNING floor_id INTO v_floor_id;

            IF v_floor_id IS NULL THEN
                SELECT f.floor_id INTO v_floor_id FROM public.floors f
                 WHERE f.station_id = v_station_id AND lower(f.floor_name) = lower(v_fl->>'label') LIMIT 1;
            END IF;

            FOR v_ar IN SELECT * FROM jsonb_array_elements(v_fl->'areas') LOOP
                INSERT INTO public.disposal_areas (floor_id, area_name, description, is_active)
                VALUES (v_floor_id, v_ar->>'name', v_ar->>'desc', true)
                ON CONFLICT (floor_id, (lower(area_name))) DO NOTHING
                RETURNING area_id INTO v_area_id;

                IF v_area_id IS NULL THEN
                    SELECT da.area_id INTO v_area_id FROM public.disposal_areas da
                     WHERE da.floor_id = v_floor_id AND lower(da.area_name) = lower(v_ar->>'name') LIMIT 1;
                END IF;

                FOR v_cat_key IN SELECT jsonb_array_elements_text(v_ar->'bins') LOOP
                    v_cat_id := CASE v_cat_key
                        WHEN 'general' THEN v_cat_general
                        WHEN 'kitchen' THEN v_cat_kitchen
                        WHEN 'plastic' THEN v_cat_plastic
                        WHEN 'paper'   THEN v_cat_paper
                        WHEN 'metal'   THEN v_cat_metal
                        WHEN 'glass'   THEN v_cat_glass
                    END;
                    IF v_cat_id IS NOT NULL THEN
                        INSERT INTO public.bins (station_id, area_id, category_id, capacity_liters, is_active)
                        VALUES (v_station_id, v_area_id, v_cat_id, 60, true)
                        ON CONFLICT DO NOTHING;
                    END IF;
                END LOOP;
            END LOOP;
        END LOOP;
    END LOOP;
END $$;

COMMIT;
