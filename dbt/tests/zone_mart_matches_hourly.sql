-- Every taxi trip has a pickup zone, so for taxis the zone mart and the hourly fact must agree exactly.
-- 2015-19 for-hire records may lack a pickup zone: for apps the gap may not exceed the rows logged without one.
WITH h AS (SELECT mode, sum(trips) AS t FROM {{ ref('fct_hourly') }} GROUP BY 1),
     z AS (SELECT mode, sum(trips) AS t FROM {{ ref('mart_zone_month') }} GROUP BY 1),
     q AS (SELECT mode, sum(info_missing_pickup_zone) AS no_zone FROM {{ ref('mart_data_quality') }} GROUP BY 1)
SELECT h.mode, h.t AS hourly, z.t AS zone, q.no_zone
FROM h JOIN z USING (mode) LEFT JOIN q USING (mode)
WHERE h.mode IN ('yellow_taxi', 'green_taxi') AND h.t <> z.t
   OR h.mode IN ('uber', 'lyft', 'other_app') AND (h.t < z.t OR h.t - z.t > coalesce(q.no_zone, 0))
