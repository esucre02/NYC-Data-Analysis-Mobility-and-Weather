-- depends_on: {{ source('raw', 'noaa_weather') }}
-- three-station weather (Central Park, JFK, LaGuardia)
WITH raw AS (
    SELECT regexp_extract(filename, 'GHCNh_(USW\d+)_', 1) AS station, *
    FROM read_parquet('{{ var('raw_path') }}/ghcnh/GHCNh_USW*.parquet', union_by_name = true, filename = true)
    WHERE precipitation_Report_Type IN ('FM15', 'FM16') OR temperature_Report_Type IN ('FM15', 'FM16')
)
SELECT station,
    date_trunc('hour', timezone('America/New_York', (DATE::TIMESTAMP) AT TIME ZONE 'UTC') + INTERVAL 9 MINUTE) AS hour_local,
    coalesce(temperature_Report_Type, precipitation_Report_Type) AS report_type,
    precipitation::DOUBLE AS precip_mm,
    list_has_any([split_part(pres_wx_AU1, ':', 2), split_part(pres_wx_AU2, ':', 2)], ['03', '04'])
      OR list_has_any([split_part(pres_wx_AW1, ':', 2), split_part(pres_wx_MW1, ':', 2), split_part(pres_wx_MW2, ':', 2)],
                      ['70','71','72','73','74','75','76','77','78','79','85','86','87']) AS is_snow_obs
FROM raw
