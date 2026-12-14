-- depends_on: {{ source('raw', 'trip_aggregates') }}
-- ported from archive/superseded/sql/history/02_marts.sql
SELECT month, mode, pu_zone, do_zone, sum(trips)::BIGINT AS trips,
       sum(sum_duration_min) / sum(trips) AS avg_duration_min, sum(sum_distance_mi) / sum(trips) AS avg_distance_mi
FROM {{ agg('od') }} GROUP BY ALL
