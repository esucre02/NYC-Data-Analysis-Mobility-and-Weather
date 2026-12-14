-- depends_on: {{ source('raw', 'noaa_weather') }}
-- ported from archive/superseded/sql/history/01_weather.sql
WITH raw AS (
    SELECT * FROM read_parquet('{{ var('raw_path') }}/ghcnh/GHCNh_USW00094728_*.parquet', union_by_name = true)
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
FROM p
