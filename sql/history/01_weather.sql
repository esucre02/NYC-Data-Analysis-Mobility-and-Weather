-- Weather, 2009 to present: NOAA GHCNh hourly for Central Park (USW00094728) + GHCN-Daily snow depth.
-- GHCNh timestamps are UTC; routine (FM15) and special (FM16) METARs. Each observation goes to the
-- nearest local clock hour (xx:51 -> next hour).
CREATE OR REPLACE TABLE stg_weather_obs AS
WITH raw AS (
    SELECT * FROM read_parquet('${RAW}/ghcnh/GHCNh_USW00094728_*.parquet', union_by_name = true)
    WHERE temperature_Report_Type IN ('FM15', 'FM16') OR precipitation_Report_Type IN ('FM15', 'FM16')
), p AS (
    SELECT
        coalesce(temperature_Report_Type, precipitation_Report_Type) AS report_type,
        timezone('America/New_York', (DATE::TIMESTAMP) AT TIME ZONE 'UTC')  AS obs_local,
        temperature::DOUBLE AS temp_c, dew_point_temperature::DOUBLE AS dew_c, wind_speed::DOUBLE AS wind_ms,
        precipitation::DOUBLE AS precip_mm,
        [split_part(pres_wx_AU1, ':', 2), split_part(pres_wx_AU2, ':', 2), split_part(pres_wx_AU3, ':', 2)] AS au,
        [split_part(pres_wx_AW1, ':', 2), split_part(pres_wx_AW2, ':', 2), split_part(pres_wx_AW3, ':', 2),
         split_part(pres_wx_MW1, ':', 2), split_part(pres_wx_MW2, ':', 2), split_part(pres_wx_MW3, ':', 2)] AS wx
    FROM raw
)
SELECT *,
    date_trunc('hour', obs_local + INTERVAL 9 MINUTE) AS hour_local,
    list_has_any(au, ['03', '04'])
      OR list_has_any(wx, ['70','71','72','73','74','75','76','77','78','79','85','86','87']) AS is_snow_obs,
    list_has_any(au, ['01', '02'])
      OR list_has_any(wx, ['50','51','52','53','54','55','56','57','58','59','60','61','62','63','64','65',
                           '66','67','68','69','80','81','82','83','84','91','92','95','97']) AS is_rain_obs
FROM p;

CREATE OR REPLACE TABLE stg_snow_daily AS
WITH d AS (
    SELECT DATE::VARCHAR AS d, DATA_VALUE::INT AS v FROM read_csv('${RAW}/ghcnd/USW00094728.csv', all_varchar = true)
    WHERE ELEMENT = 'SNWD'
    UNION ALL
    SELECT column1, column3::INT FROM read_csv('${RAW}/ghcnd/cp_*.csv', header = false, all_varchar = true)
    WHERE column2 = 'SNWD'
)
SELECT strptime(d, '%Y%m%d')::DATE AS obs_date, max(v) / 10.0 AS snow_depth_cm   -- SNWD is in mm
FROM d WHERE d >= '20090101' GROUP BY 1;

CREATE OR REPLACE TABLE dim_weather_hour AS
WITH spine AS (
    SELECT unnest(generate_series(TIMESTAMP '${START}', TIMESTAMP '${END}' - INTERVAL 1 HOUR, INTERVAL 1 HOUR)) AS hour_local
), agg AS (
    SELECT hour_local,
        coalesce(avg(temp_c) FILTER (WHERE report_type = 'FM15'), avg(temp_c)) AS temp_c,
        avg(dew_c) AS dew_c, avg(wind_ms) AS wind_ms,
        max(precip_mm) FILTER (WHERE report_type = 'FM15') AS precip_mm,
        bool_or(is_snow_obs) AS snow_obs, bool_or(is_rain_obs) AS rain_obs, count(*) AS n_obs
    FROM stg_weather_obs GROUP BY 1
), j AS (
    SELECT s.hour_local, a.temp_c, a.dew_c, a.wind_ms, a.precip_mm,
           coalesce(a.snow_obs, false) AS snow_obs, coalesce(a.rain_obs, false) AS rain_obs, coalesce(a.n_obs, 0) AS n_obs
    FROM spine s LEFT JOIN agg a USING (hour_local)
), f AS (
    SELECT hour_local,
        coalesce(temp_c, last_value(temp_c IGNORE NULLS) OVER w) AS temp_c,
        coalesce(wind_ms, last_value(wind_ms IGNORE NULLS) OVER w) AS wind_ms,
        coalesce(precip_mm, 0) AS precip_mm, snow_obs, rain_obs, n_obs, temp_c IS NULL AS temp_imputed
    FROM j WINDOW w AS (ORDER BY hour_local ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
)
SELECT
    f.hour_local, f.hour_local::DATE AS date_local,
    round(f.temp_c * 9 / 5 + 32, 1) AS temp_f, round(f.wind_ms, 1) AS wind_ms, f.precip_mm,
    f.snow_obs AS is_snow,
    CASE WHEN f.snow_obs THEN 'snow'
         WHEN f.precip_mm >= 7.6 THEN 'heavy_rain'
         WHEN f.precip_mm >= 2.5 THEN 'moderate_rain'
         WHEN f.precip_mm >= 0.1 OR f.rain_obs THEN 'light_rain'
         ELSE 'dry' END AS precip_class,
    CASE WHEN f.temp_c * 9 / 5 + 32 < 32 THEN '<32F' WHEN f.temp_c * 9 / 5 + 32 < 45 THEN '32-45F'
         WHEN f.temp_c * 9 / 5 + 32 < 60 THEN '45-60F' WHEN f.temp_c * 9 / 5 + 32 < 75 THEN '60-75F'
         WHEN f.temp_c * 9 / 5 + 32 < 85 THEN '75-85F' ELSE '85F+' END AS temp_bin,
    coalesce(d.snow_depth_cm, 0) AS snow_depth_cm, f.temp_imputed, f.n_obs
FROM f LEFT JOIN stg_snow_daily d ON d.obs_date = f.hour_local::DATE;
