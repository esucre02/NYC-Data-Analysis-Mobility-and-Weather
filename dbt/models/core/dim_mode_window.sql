-- ported from archive/superseded/sql/history/02_marts.sql
SELECT mode, date_trunc('month', min(hour_local)) AS first_month, date_trunc('month', max(hour_local)) + INTERVAL 1 MONTH AS end_month
FROM {{ ref("fct_hourly") }} GROUP BY 1
