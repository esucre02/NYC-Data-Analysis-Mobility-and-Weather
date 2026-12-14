-- three-station weather (Central Park, JFK, LaGuardia)
WITH st AS (
    SELECT hour_local, station,
           coalesce(max(precip_mm) FILTER (WHERE report_type = 'FM15'), 0) AS precip_mm, bool_or(is_snow_obs) AS snow
    FROM {{ ref("stg_weather_obs_stations") }} GROUP BY 1, 2
), city AS (
    SELECT hour_local, count(*) AS stations_reporting, median(precip_mm) AS precip_mm_median, max(precip_mm) AS precip_mm_max,
           sum(snow::INT) AS stations_snow,
           max(precip_mm) FILTER (WHERE station = 'USW00094789') AS jfk_mm,
           max(precip_mm) FILTER (WHERE station = 'USW00014732') AS lga_mm
    FROM st GROUP BY 1
)
SELECT w.hour_local, w.precip_class AS precip_class_cp, c.stations_reporting, c.precip_mm_median, c.precip_mm_max, c.jfk_mm, c.lga_mm,
    CASE WHEN coalesce(c.stations_snow, 0) >= 2 OR (w.is_snow AND coalesce(c.stations_reporting, 1) < 2) THEN 'snow'
         WHEN c.precip_mm_median >= 7.6 THEN 'heavy_rain'
         WHEN c.precip_mm_median >= 2.5 THEN 'moderate_rain'
         WHEN c.precip_mm_median >= 0.1 THEN 'light_rain'
         WHEN c.stations_reporting IS NULL THEN w.precip_class
         ELSE 'dry' END AS precip_class_city
FROM {{ ref("dim_weather_hour") }} w LEFT JOIN city c USING (hour_local)
