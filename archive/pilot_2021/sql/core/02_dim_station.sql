-- Core: Citi Bike stations (start or end), with a robust location (median of trip coordinates).
CREATE OR REPLACE TABLE dim_station AS
WITH ends AS (
    SELECT start_station_id AS station_id, start_station_name AS station_name, start_lat AS lat, start_lng AS lng
    FROM stg_citibike WHERE start_station_id IS NOT NULL
    UNION ALL
    SELECT end_station_id, end_station_name, end_lat, end_lng
    FROM stg_citibike WHERE end_station_id IS NOT NULL
)
SELECT
    station_id,
    mode(station_name)        AS station_name,
    median(lat)               AS lat,
    median(lng)               AS lng,
    count(*)                  AS n_trip_ends
FROM ends
WHERE lat BETWEEN 40.4 AND 41.0 AND lng BETWEEN -74.3 AND -73.6
GROUP BY 1;
