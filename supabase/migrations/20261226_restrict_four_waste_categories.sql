-- SortSense Data Migration: Standardize all stations & waste_categories to the
-- 4 core AI-classified waste streams: Plastic, Paper, Metal, and General Waste.
-- Removes unmonitored/unclassified Glass and Kitchen Waste bins & categories,
-- removes disposal areas that only existed for Kitchen Waste, and guarantees
-- every active disposal area has all 4 canonical bins.
-- Fully idempotent.

BEGIN;

-- 1. Remove any bin_status rows attached to non-4-category bins that have no history
DELETE FROM public.bin_status bs
 USING public.bins b
  JOIN public.waste_categories wc ON wc.category_id = b.category_id
 WHERE bs.bin_id = b.bin_id
   AND lower(wc.category_name) NOT IN ('plastic', 'paper', 'metal', 'general', 'general waste')
   AND NOT EXISTS (SELECT 1 FROM public.drop_events de WHERE de.actual_bin_id = b.bin_id)
   AND NOT EXISTS (SELECT 1 FROM public.bin_emptying_events be WHERE be.bin_id = b.bin_id)
   AND NOT EXISTS (SELECT 1 FROM public.sensors sn WHERE sn.bin_id = b.bin_id);

-- 2. Delete non-4-category bins (Glass, Kitchen Waste, etc.) when unreferenced by history/sensors
DELETE FROM public.bins b
 USING public.waste_categories wc
 WHERE wc.category_id = b.category_id
   AND lower(wc.category_name) NOT IN ('plastic', 'paper', 'metal', 'general', 'general waste')
   AND NOT EXISTS (SELECT 1 FROM public.drop_events de WHERE de.actual_bin_id = b.bin_id)
   AND NOT EXISTS (SELECT 1 FROM public.bin_emptying_events be WHERE be.bin_id = b.bin_id)
   AND NOT EXISTS (SELECT 1 FROM public.sensors sn WHERE sn.bin_id = b.bin_id);

-- 3. Remove any disposal_areas now left with zero bins (e.g., Hua Dorm "Right Side Door" kitchen-only spot)
DELETE FROM public.disposal_areas da
 WHERE NOT EXISTS (
     SELECT 1 FROM public.bins b WHERE b.area_id = da.area_id
 );

-- 4. Tidy Hua Dorm location text that previously referenced the removed Kitchen Waste spot
UPDATE public.locations l
   SET location_name = 'Main Gate & Central Stairway',
       description   = 'Multi-area station covering Outside Main Gate and Central Stairway.'
  FROM public.stations s
 WHERE s.location_id = l.location_id
   AND s.station_code = 'ST-DORM-HUA';

-- 5. Remove non-4-category waste_categories if unreferenced (otherwise deactivate them)
DELETE FROM public.waste_categories wc
 WHERE lower(wc.category_name) NOT IN ('plastic', 'paper', 'metal', 'general', 'general waste')
   AND NOT EXISTS (SELECT 1 FROM public.bins b WHERE b.category_id = wc.category_id)
   AND NOT EXISTS (SELECT 1 FROM public.drop_events de WHERE de.classified_category_id = wc.category_id);

UPDATE public.waste_categories
   SET is_active = false
 WHERE lower(category_name) NOT IN ('plastic', 'paper', 'metal', 'general', 'general waste');

-- 6. Guarantee every active disposal_area has all 4 canonical bins (Plastic, Paper, Metal, General Waste)
INSERT INTO public.bins (station_id, area_id, category_id, capacity_liters, is_active)
SELECT
    f.station_id,
    da.area_id,
    wc.category_id,
    60,
    true
  FROM public.disposal_areas da
  JOIN public.floors f ON f.floor_id = da.floor_id
  JOIN public.stations s ON s.station_id = f.station_id
 CROSS JOIN public.waste_categories wc
 WHERE da.is_active = true
   AND f.is_active = true
   AND s.is_active = true
   AND wc.is_active = true
   AND lower(wc.category_name) IN ('plastic', 'paper', 'metal', 'general', 'general waste')
   AND NOT EXISTS (
       SELECT 1
         FROM public.bins existing
        WHERE existing.area_id = da.area_id
          AND existing.category_id = wc.category_id
   )
ON CONFLICT DO NOTHING;

COMMIT;
