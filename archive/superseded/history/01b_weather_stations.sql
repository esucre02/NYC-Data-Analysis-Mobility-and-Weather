-- Three-station weather: Central Park (USW00094728), JFK (USW00094789), LaGuardia (USW00014732).
-- One Central Park gauge misses storms that hit Queens or the airports; this builds a city-level precipitation class
-- from the median hourly precipitation of the three stations, with snow when at least two stations report it.
CREATE OR REPLACE TABLE stg_weather_obs_stations AS
WITH raw AS (
    SELECT regexp_extract(filename, 'GHCNh_(USW\d+)_', 1) AS station, *
    FROM read_parquet('${RAW}/ghcnh/GHCNh_USW*.parquet', union_by_name = true, filename = true)
    WHERE precipitation_Report_Type IN ('FM15', 'FM16') OR temperature_Report_Type IN ('FM15', 'FM16')
)
SELECT station,
    date_trunc('hour', timezone('America/New_York', (DATE::TIMESTAMP) AT TIME ZONE 'UTC') + INTERVAL 9 MINUTE) AS hour_local,
    coalesce(temperature_Report_Type, precipitation_Report_Type) AS report_type,
    precipitation::DOUBLE AS precip_mm,
    list_has_any([split_part(pres_wx_AU1, ':', 2), split_part(pres_wx_AU2, ':', 2)], ['03', '04'])
      OR list_has_any([split_part(pres_wx_AW1, ':', 2), split_part(pres_wx_MW1, ':', 2), split_part(pres_wx_MW2, ':', 2)],
                      ['70','71','72','73','74','75','76','77','78','79','85','86','87']) AS is_snow_obs
FROM raw;

CREATE OR REPLACE TABLE dim_weather_hour_stations AS
WITH st AS (
    SELECT hour_local, station,
           coalesce(max(precip_mm) FILTER (WHERE report_type = 'FM15'), 0) AS precip_mm, bool_or(is_snow_obs) AS snow
    FROM stg_weather_obs_stations GROUP BY 1, 2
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
FROM dim_weather_hour w LEFT JOIN city c USING (hour_local);
