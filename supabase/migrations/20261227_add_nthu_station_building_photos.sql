-- SortSense Data Migration: Populate real NTHU campus building & dormitory photos
-- (Wikimedia Commons CC-licensed 1280px photos) for all stations missing an image_url.
-- Idempotent: only updates rows where image_url IS NULL OR btrim(image_url) = ''.

BEGIN;

WITH station_photos(station_code, image_url) AS (
    VALUES
        -- 1. Academic & Shared Campus Stations (exact building photos)
        ('ST-CHEM-ENG2',        'https://upload.wikimedia.org/wikipedia/commons/thumb/6/6a/Chemistry_and_Power_Mechanical_Engineering_Building_of_National_Tsing_Hua_University_01.jpg/1280px-Chemistry_and_Power_Mechanical_Engineering_Building_of_National_Tsing_Hua_University_01.jpg'),
        ('ST-ENG1',             'https://upload.wikimedia.org/wikipedia/commons/thumb/4/4a/NTHU_Engineering_Building_I_2021-12-14.jpg/1280px-NTHU_Engineering_Building_I_2021-12-14.jpg'),
        ('ST-WANGHONG-HUB',     'https://upload.wikimedia.org/wikipedia/commons/thumb/0/07/NTHU_Learning_Resource_Center_%28Macronix_Building%29_2022-04-25.jpg/1280px-NTHU_Learning_Resource_Center_%28Macronix_Building%29_2022-04-25.jpg'),
        ('ST-MAT-SCI',          'https://upload.wikimedia.org/wikipedia/commons/thumb/2/2b/NTHU_Materials_Science_%26_Technology_Bldg%2C_Nov_2024.jpg/1280px-NTHU_Materials_Science_%26_Technology_Bldg%2C_Nov_2024.jpg'),
        ('ST-ESS-GREEN',        'https://upload.wikimedia.org/wikipedia/commons/thumb/2/21/NTHU_Engineering_and_System_Science_Building_2021-04-14.jpg/1280px-NTHU_Engineering_and_System_Science_Building_2021-04-14.jpg'),

        -- 2. Dormitories - 1st Service Center
        ('ST-DORM-YI',          'https://upload.wikimedia.org/wikipedia/commons/thumb/4/48/View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg/1280px-View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg'),
        ('ST-DORM-CHING',       'https://upload.wikimedia.org/wikipedia/commons/thumb/4/48/View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg/1280px-View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg'),
        ('ST-DORM-HSIN',        'https://upload.wikimedia.org/wikipedia/commons/thumb/4/48/View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg/1280px-View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg'),
        ('ST-DORM-SHAN',        'https://upload.wikimedia.org/wikipedia/commons/thumb/4/48/View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg/1280px-View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg'),
        ('ST-DORM-MING-PING',   'https://upload.wikimedia.org/wikipedia/commons/thumb/4/48/View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg/1280px-View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg'),
        ('ST-DORM-CHENG',       'https://upload.wikimedia.org/wikipedia/commons/thumb/4/48/View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg/1280px-View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg'),
        ('ST-DORM-HUA',         'https://upload.wikimedia.org/wikipedia/commons/thumb/4/48/View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg/1280px-View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg'),
        ('ST-DORM-SHIUE',       'https://upload.wikimedia.org/wikipedia/commons/thumb/4/48/View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg/1280px-View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg'),
        ('ST-DORM-HUNG',        'https://upload.wikimedia.org/wikipedia/commons/thumb/4/48/View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg/1280px-View_of_Dorm_Buildings_in_National_Tsing_Hua_University.jpg'),

        -- 3. Dormitories - 2nd Service Center (near Feng Yun / Dorm Cluster)
        ('ST-DORM-LI',          'https://upload.wikimedia.org/wikipedia/commons/thumb/e/ed/NTHU_Feng_Yun_Building_2022-10-11.jpg/1280px-NTHU_Feng_Yun_Building_2022-10-11.jpg'),
        ('ST-DORM-JEN',         'https://upload.wikimedia.org/wikipedia/commons/thumb/e/ed/NTHU_Feng_Yun_Building_2022-10-11.jpg/1280px-NTHU_Feng_Yun_Building_2022-10-11.jpg'),
        ('ST-DORM-SHYR',        'https://upload.wikimedia.org/wikipedia/commons/thumb/e/ed/NTHU_Feng_Yun_Building_2022-10-11.jpg/1280px-NTHU_Feng_Yun_Building_2022-10-11.jpg'),
        ('ST-DORM-SHINN',       'https://upload.wikimedia.org/wikipedia/commons/thumb/e/ed/NTHU_Feng_Yun_Building_2022-10-11.jpg/1280px-NTHU_Feng_Yun_Building_2022-10-11.jpg'),
        ('ST-DORM-SHUO',        'https://upload.wikimedia.org/wikipedia/commons/thumb/e/ed/NTHU_Feng_Yun_Building_2022-10-11.jpg/1280px-NTHU_Feng_Yun_Building_2022-10-11.jpg'),
        ('ST-DORM-RU',          'https://upload.wikimedia.org/wikipedia/commons/thumb/e/ed/NTHU_Feng_Yun_Building_2022-10-11.jpg/1280px-NTHU_Feng_Yun_Building_2022-10-11.jpg'),

        -- 4. Dormitories - 3rd Service Center (Girls Dorms: Ya, Jing, Huei, Wen)
        ('ST-DORM-YA-JING-HUEI', 'https://upload.wikimedia.org/wikipedia/commons/thumb/6/69/Back_gate_of_the_Girls_Dorm_of_National_Tsing_Hua_University.jpg/1280px-Back_gate_of_the_Girls_Dorm_of_National_Tsing_Hua_University.jpg'),
        ('ST-DORM-WEN',          'https://upload.wikimedia.org/wikipedia/commons/thumb/6/69/Back_gate_of_the_Girls_Dorm_of_National_Tsing_Hua_University.jpg/1280px-Back_gate_of_the_Girls_Dorm_of_National_Tsing_Hua_University.jpg')
)
UPDATE public.stations AS s
   SET image_url = sp.image_url
  FROM station_photos AS sp
 WHERE s.station_code = sp.station_code
   AND (s.image_url IS NULL OR btrim(s.image_url) = '');

COMMIT;
