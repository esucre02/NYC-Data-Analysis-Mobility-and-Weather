-- depends_on: {{ source('raw', 'trip_aggregates') }}
-- ported from archive/superseded/sql/history/02_marts.sql
SELECT month, mode, zone_id, sum(trips)::BIGINT AS trips
FROM {{ agg('zone_hod') }} GROUP BY ALL
