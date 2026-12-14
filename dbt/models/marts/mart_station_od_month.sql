-- depends_on: {{ source('raw', 'trip_aggregates') }}
-- ported from archive/superseded/sql/history/02_marts.sql
SELECT month, start_name, end_name, sum(trips)::BIGINT AS trips, sum(sum_duration_min) / sum(trips) AS avg_duration_min
FROM {{ agg('station_od') }} GROUP BY ALL
