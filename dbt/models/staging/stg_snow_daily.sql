-- depends_on: {{ source('raw', 'noaa_weather') }}
-- ported from archive/superseded/sql/history/01_weather.sql
WITH d AS (
    SELECT DATE::VARCHAR AS d, DATA_VALUE::INT AS v FROM read_csv('{{ var('raw_path') }}/ghcnd/USW00094728.csv', all_varchar = true)
    WHERE ELEMENT = 'SNWD'
    UNION ALL
    SELECT column1, column3::INT FROM read_csv('{{ var('raw_path') }}/ghcnd/cp_*.csv', header = false, all_varchar = true)
    WHERE column2 = 'SNWD'
)
SELECT strptime(d, '%Y%m%d')::DATE AS obs_date, max(v) / 10.0 AS snow_depth_cm   -- SNWD is in mm
FROM d WHERE d >= '20090101' GROUP BY 1
