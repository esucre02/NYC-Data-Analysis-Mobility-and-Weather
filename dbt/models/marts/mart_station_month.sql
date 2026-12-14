-- depends_on: {{ source('raw', 'trip_aggregates') }}
-- ported from archive/superseded/sql/history/02_marts.sql
SELECT month, station_name, median(lat) AS lat, median(lng) AS lng, sum(trips)::BIGINT AS trips, sum(member_trips)::BIGINT AS member_trips
FROM {{ agg('station') }} GROUP BY ALL
