-- depends_on: {{ source('raw', 'trip_aggregates') }}
-- ported from archive/superseded/sql/history/02_marts.sql
SELECT hour_local, mode, sum(trips)::BIGINT AS trips, sum(sum_duration_min) AS sum_duration_min, sum(sum_distance_mi) AS sum_distance_mi
FROM {{ agg('hourly') }} GROUP BY ALL
