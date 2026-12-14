-- depends_on: {{ source('raw', 'trip_aggregates') }}
-- Data-quality audit: raw rows and rows failing each cleaning rule, per source file and month (rules v2).
SELECT month, job, mode, raw_rows, fail_month, fail_duration, fail_distance, fail_zone, fail_speed, fail_fare, duplicates,
       info_negative_app_fare, info_missing_pickup_zone, kept_v1_rules, kept,
       raw_rows - kept AS removed, round(100.0 * (raw_rows - kept) / nullif(raw_rows, 0), 3) AS removed_pct
FROM {{ agg('dq') }}
