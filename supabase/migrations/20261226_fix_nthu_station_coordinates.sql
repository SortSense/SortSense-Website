-- SortSense Data Migration: Pin all 22 seeded NTHU campus stations to verified
-- OpenStreetMap building footprint coordinates (National Tsing Hua University Main Campus).
-- Idempotent: matches by public.stations.station_code and updates the linked public.locations row.

BEGIN;

WITH verified_coords(station_code, latitude, longitude) AS (
    VALUES
        -- 1. Academic & Shared Campus Stations
        ('ST-CHEM-ENG2',        24.796503::DOUBLE PRECISION, 120.995675::DOUBLE PRECISION),
        ('ST-ENG1',             24.795040::DOUBLE PRECISION, 120.996460::DOUBLE PRECISION),
        ('ST-WANGHONG-HUB',     24.795320::DOUBLE PRECISION, 120.994350::DOUBLE PRECISION),
        ('ST-MAT-SCI',          24.796810::DOUBLE PRECISION, 120.991240::DOUBLE PRECISION),
        ('ST-ESS-GREEN',        24.790846::DOUBLE PRECISION, 120.991150::DOUBLE PRECISION),

        -- 2. Dormitories - 1st Service Center
        ('ST-DORM-YI',          24.791026::DOUBLE PRECISION, 120.993994::DOUBLE PRECISION),
        ('ST-DORM-CHING',       24.791151::DOUBLE PRECISION, 120.993231::DOUBLE PRECISION),
        ('ST-DORM-HSIN',        24.791664::DOUBLE PRECISION, 120.992976::DOUBLE PRECISION),
        ('ST-DORM-SHAN',        24.792115::DOUBLE PRECISION, 120.993587::DOUBLE PRECISION),
        ('ST-DORM-MING-PING',   24.792613::DOUBLE PRECISION, 120.993244::DOUBLE PRECISION),
        ('ST-DORM-CHENG',       24.791313::DOUBLE PRECISION, 120.994046::DOUBLE PRECISION),
        ('ST-DORM-HUA',         24.791719::DOUBLE PRECISION, 120.994172::DOUBLE PRECISION),
        ('ST-DORM-SHIUE',       24.789972::DOUBLE PRECISION, 120.993237::DOUBLE PRECISION),
        ('ST-DORM-HUNG',        24.790461::DOUBLE PRECISION, 120.993833::DOUBLE PRECISION),

        -- 3. Dormitories - 2nd Service Center
        ('ST-DORM-LI',          24.791089::DOUBLE PRECISION, 120.995414::DOUBLE PRECISION),
        ('ST-DORM-JEN',         24.791426::DOUBLE PRECISION, 120.995807::DOUBLE PRECISION),
        ('ST-DORM-SHYR',        24.791481::DOUBLE PRECISION, 120.995201::DOUBLE PRECISION),
        ('ST-DORM-SHINN',       24.791140::DOUBLE PRECISION, 120.995830::DOUBLE PRECISION),
        ('ST-DORM-SHUO',        24.791126::DOUBLE PRECISION, 120.996930::DOUBLE PRECISION),
        ('ST-DORM-RU',          24.790577::DOUBLE PRECISION, 120.994625::DOUBLE PRECISION),

        -- 4. Dormitories - 3rd Service Center
        ('ST-DORM-YA-JING-HUEI', 24.792462::DOUBLE PRECISION, 120.991469::DOUBLE PRECISION),
        ('ST-DORM-WEN',          24.792064::DOUBLE PRECISION, 120.990884::DOUBLE PRECISION)
)
UPDATE public.locations AS l
   SET latitude  = vc.latitude,
       longitude = vc.longitude
  FROM public.stations AS s
  JOIN verified_coords AS vc ON vc.station_code = s.station_code
 WHERE l.location_id = s.location_id;

COMMIT;
