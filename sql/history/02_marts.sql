-- Marts over the monthly aggregates written by pipeline/history/process.py.
-- Mode activity windows: a mode's hours count only between its first and last month with data.
CREATE OR REPLACE TABLE fct_hourly AS
SELECT hour_local, mode, sum(trips)::BIGINT AS trips, sum(sum_duration_min) AS sum_duration_min, sum(sum_distance_mi) AS sum_distance_mi
FROM read_parquet('${AGG}/hourly/*.parquet') GROUP BY ALL;

CREATE OR REPLACE TABLE dim_mode_window AS
SELECT mode, date_trunc('month', min(hour_local)) AS first_month, date_trunc('month', max(hour_local)) + INTERVAL 1 MONTH AS end_month
FROM fct_hourly GROUP BY 1;

CREATE OR REPLACE TABLE mart_hourly_mode AS
WITH holidays AS (
    SELECT DISTINCT d FROM (
        SELECT make_date(y, 1, 1) d FROM range(2009, 2027) t(y) UNION ALL
        SELECT make_date(y, 7, 4) FROM range(2009, 2027) t(y) UNION ALL
        SELECT make_date(y, 12, 25) FROM range(2009, 2027) t(y) UNION ALL
        SELECT make_date(y, 11, 1) + INTERVAL ((4 - isodow(make_date(y, 11, 1)) + 7) % 7 + 21) DAY FROM range(2009, 2027) t(y) UNION ALL -- Thanksgiving
        SELECT make_date(y, 5, 31) - INTERVAL ((isodow(make_date(y, 5, 31)) - 1) % 7) DAY FROM range(2009, 2027) t(y) UNION ALL      -- Memorial Day
        SELECT make_date(y, 9, 1) + INTERVAL ((8 - isodow(make_date(y, 9, 1))) % 7) DAY FROM range(2009, 2027) t(y)                  -- Labor Day
    )
)
SELECT w.hour_local, m.mode, coalesce(h.trips, 0) AS trips,
       hour(w.hour_local) AS hour_of_day, isodow(w.hour_local) AS dow,
       isodow(w.hour_local) >= 6 OR w.date_local IN (SELECT d::DATE FROM holidays) AS is_weekend_or_holiday,
       year(w.hour_local) AS year, month(w.hour_local) AS month,
       strftime(w.hour_local, '%G-%V') AS iso_week,
       w.* EXCLUDE (hour_local)
FROM dim_weather_hour w
JOIN dim_mode_window m ON w.hour_local >= m.first_month AND w.hour_local < m.end_month
LEFT JOIN fct_hourly h ON h.hour_local = w.hour_local AND h.mode = m.mode;

CREATE OR REPLACE TABLE mart_zone_month AS
SELECT month, mode, zone_id, sum(trips)::BIGINT AS trips
FROM read_parquet('${AGG}/zone_hod/*.parquet') GROUP BY ALL;

CREATE OR REPLACE TABLE mart_zone_hod_year AS
SELECT year(month) AS year, mode, zone_id, hod, sum(trips)::BIGINT AS trips
FROM read_parquet('${AGG}/zone_hod/*.parquet') GROUP BY ALL;

CREATE OR REPLACE TABLE mart_od_month AS
SELECT month, mode, pu_zone, do_zone, sum(trips)::BIGINT AS trips,
       sum(sum_duration_min) / sum(trips) AS avg_duration_min, sum(sum_distance_mi) / sum(trips) AS avg_distance_mi
FROM read_parquet('${AGG}/od/*.parquet') GROUP BY ALL;

CREATE OR REPLACE TABLE mart_station_month AS
SELECT month, station_name, median(lat) AS lat, median(lng) AS lng, sum(trips)::BIGINT AS trips, sum(member_trips)::BIGINT AS member_trips
FROM read_parquet('${AGG}/station/*.parquet') GROUP BY ALL;

CREATE OR REPLACE TABLE mart_station_od_month AS
SELECT month, start_name, end_name, sum(trips)::BIGINT AS trips, sum(sum_duration_min) / sum(trips) AS avg_duration_min
FROM read_parquet('${AGG}/station_od/*.parquet') GROUP BY ALL;
