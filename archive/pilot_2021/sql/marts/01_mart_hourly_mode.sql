-- Mart: hourly demand per mode joined to weather + calendar. The modelling table for elasticity.
CREATE OR REPLACE TABLE mart_hourly_mode AS
WITH modes AS (SELECT unnest(['yellow_taxi', 'green_taxi', 'citi_bike']) AS mode),
counts AS (
    SELECT pickup_hour, mode, count(*) AS trips,
           avg(duration_min) AS avg_duration_min, avg(distance_mi) AS avg_distance_mi
    FROM fct_trips GROUP BY ALL
), holidays AS (
    SELECT unnest([DATE '2021-01-01', DATE '2021-01-18', DATE '2021-02-15', DATE '2021-05-31',
                   DATE '2021-06-18', DATE '2021-07-05']) AS d
)
SELECT
    w.hour_local,
    m.mode,
    coalesce(c.trips, 0)                         AS trips,
    c.avg_duration_min,
    c.avg_distance_mi,
    hour(w.hour_local)                           AS hour_of_day,
    isodow(w.hour_local)                         AS dow,
    isodow(w.hour_local) >= 6 OR w.date_local IN (SELECT d FROM holidays) AS is_weekend_or_holiday,
    weekofyear(w.hour_local)                     AS iso_week,
    month(w.hour_local)                          AS month,
    w.* EXCLUDE (hour_local)
FROM dim_weather_hour w
CROSS JOIN modes m
LEFT JOIN counts c ON c.pickup_hour = w.hour_local AND c.mode = m.mode;
