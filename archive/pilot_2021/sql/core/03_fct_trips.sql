-- Core: unified, cleaned trip fact across modes. One row per trip.
-- Cleaning rules (applied to all modes):
--   pickup inside the study window; 1 min <= duration <= 3 h
-- Taxi only: 0 < distance <= 100 mi; 0 <= fare < 1000; known pickup zone (1-263)
-- Bike only: known start station with a located station record
CREATE OR REPLACE TABLE fct_trips AS
WITH taxi AS (
    SELECT * FROM stg_yellow
    UNION ALL BY NAME
    SELECT * FROM stg_green
), taxi_clean AS (
    SELECT
        mode,
        pickup_at,
        dropoff_at,
        date_diff('second', pickup_at, dropoff_at) / 60.0  AS duration_min,
        distance_mi,
        pu_zone_id,
        do_zone_id,
        NULL::VARCHAR AS start_station_id,
        NULL::VARCHAR AS end_station_id,
        NULL::VARCHAR AS rider_type,
        NULL::VARCHAR AS bike_type,
        passenger_count,
        fare_usd,
        total_usd
    FROM taxi
    WHERE pickup_at >= TIMESTAMP '${START}' AND pickup_at < TIMESTAMP '${END}'
      AND dropoff_at > pickup_at
      AND date_diff('second', pickup_at, dropoff_at) BETWEEN 60 AND 10800
      AND distance_mi > 0 AND distance_mi <= 100
      AND fare_usd >= 0 AND fare_usd < 1000
      AND pu_zone_id BETWEEN 1 AND 263
), bike_clean AS (
    SELECT
        b.mode,
        b.pickup_at,
        b.dropoff_at,
        date_diff('second', b.pickup_at, b.dropoff_at) / 60.0 AS duration_min,
        -- straight-line (haversine) distance in miles between stations
        2 * 3958.8 * asin(sqrt(
            pow(sin(radians(e.lat - s.lat) / 2), 2) +
            cos(radians(s.lat)) * cos(radians(e.lat)) * pow(sin(radians(e.lng - s.lng) / 2), 2)
        ))                                                      AS distance_mi,
        sz.zone_id                                              AS pu_zone_id,
        ez.zone_id                                              AS do_zone_id,
        b.start_station_id,
        b.end_station_id,
        b.rider_type,
        b.bike_type,
        NULL::INT     AS passenger_count,
        NULL::DOUBLE  AS fare_usd,
        NULL::DOUBLE  AS total_usd
    FROM stg_citibike b
    JOIN dim_station s ON s.station_id = b.start_station_id
    LEFT JOIN dim_station e ON e.station_id = b.end_station_id
    LEFT JOIN station_zone sz ON sz.station_id = b.start_station_id
    LEFT JOIN station_zone ez ON ez.station_id = b.end_station_id
    WHERE b.pickup_at >= TIMESTAMP '${START}' AND b.pickup_at < TIMESTAMP '${END}'
      AND date_diff('second', b.pickup_at, b.dropoff_at) BETWEEN 60 AND 10800
)
SELECT
    t.*,
    date_trunc('hour', t.pickup_at) AS pickup_hour
FROM (SELECT * FROM taxi_clean UNION ALL BY NAME SELECT * FROM bike_clean) t
ORDER BY pickup_hour, mode;
