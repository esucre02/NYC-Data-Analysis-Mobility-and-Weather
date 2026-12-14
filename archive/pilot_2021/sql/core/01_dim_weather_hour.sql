-- Core: one row per local clock hour in the study window, with weather features.
CREATE OR REPLACE TABLE dim_weather_hour AS
WITH spine AS (
    SELECT unnest(generate_series(TIMESTAMP '${START}', TIMESTAMP '${END}' - INTERVAL 1 HOUR, INTERVAL 1 HOUR)) AS hour_local
), agg AS (
    SELECT
        hour_local,
        avg(temp_c) FILTER (WHERE report_type = 'FM-15')   AS temp_c_routine,
        avg(temp_c)                                         AS temp_c_any,
        avg(dew_c)                                          AS dew_c,
        avg(wind_ms)                                        AS wind_ms,
        max(precip_1h_mm) FILTER (WHERE report_type = 'FM-15') AS precip_mm,
        bool_or(is_snow_obs)                                AS snow_obs,
        bool_or(is_rain_obs)                                AS rain_obs,
        count(*)                                            AS n_obs
    FROM stg_weather_obs
    GROUP BY 1
), joined AS (
    SELECT s.hour_local, coalesce(a.temp_c_routine, a.temp_c_any) AS temp_c, a.dew_c, a.wind_ms,
           a.precip_mm, coalesce(a.snow_obs, false) AS snow_obs, coalesce(a.rain_obs, false) AS rain_obs,
           coalesce(a.n_obs, 0) AS n_obs
    FROM spine s LEFT JOIN agg a USING (hour_local)
), filled AS (
    SELECT
        hour_local,
        coalesce(temp_c, last_value(temp_c IGNORE NULLS) OVER w)  AS temp_c,
        coalesce(dew_c,  last_value(dew_c  IGNORE NULLS) OVER w)  AS dew_c,
        coalesce(wind_ms, last_value(wind_ms IGNORE NULLS) OVER w) AS wind_ms,
        coalesce(precip_mm, 0)                                    AS precip_mm,
        snow_obs, rain_obs, n_obs,
        temp_c IS NULL                                            AS temp_imputed
    FROM joined
    WINDOW w AS (ORDER BY hour_local ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
)
SELECT
    f.hour_local,
    f.hour_local::DATE                                   AS date_local,
    round(f.temp_c, 1)                                   AS temp_c,
    round(f.temp_c * 9 / 5 + 32, 1)                      AS temp_f,
    round(f.dew_c, 1)                                    AS dew_c,
    round(f.wind_ms, 1)                                  AS wind_ms,
    f.precip_mm,
    f.snow_obs                                           AS is_snow,
    (f.precip_mm >= 0.1 OR f.rain_obs) AND NOT f.snow_obs AS is_rain,
    CASE WHEN f.snow_obs                THEN 'snow'
         WHEN f.precip_mm >= 7.6        THEN 'heavy_rain'
         WHEN f.precip_mm >= 2.5        THEN 'moderate_rain'
         WHEN f.precip_mm >= 0.1 OR f.rain_obs THEN 'light_rain'
         ELSE 'dry' END                                  AS precip_class,
    CASE WHEN f.temp_c * 9 / 5 + 32 < 32 THEN '<32F'
         WHEN f.temp_c * 9 / 5 + 32 < 45 THEN '32-45F'
         WHEN f.temp_c * 9 / 5 + 32 < 60 THEN '45-60F'
         WHEN f.temp_c * 9 / 5 + 32 < 75 THEN '60-75F'
         WHEN f.temp_c * 9 / 5 + 32 < 85 THEN '75-85F'
         ELSE '85F+' END                                 AS temp_bin,
    coalesce(d.snow_depth_cm, 0)                         AS snow_depth_cm,
    f.temp_imputed,
    f.n_obs
FROM filled f
LEFT JOIN stg_weather_daily d ON d.obs_date = f.hour_local::DATE;
