-- Staging: Citi Bike trips (2021 schema: ride_id, rideable_type, member_casual).
CREATE OR REPLACE TABLE stg_citibike AS
SELECT
    'citi_bike'                          AS mode,
    ride_id,
    rideable_type                        AS bike_type,
    started_at::TIMESTAMP                AS pickup_at,
    ended_at::TIMESTAMP                  AS dropoff_at,
    start_station_name,
    start_station_id,
    end_station_name,
    end_station_id,
    start_lat::DOUBLE                    AS start_lat,
    start_lng::DOUBLE                    AS start_lng,
    end_lat::DOUBLE                      AS end_lat,
    end_lng::DOUBLE                      AS end_lng,
    member_casual                        AS rider_type
FROM read_csv('${RAW}/citibike/csv/*.csv', header = true, union_by_name = true,
              types = {'start_station_id': 'VARCHAR', 'end_station_id': 'VARCHAR',
                       'start_lat': 'DOUBLE', 'start_lng': 'DOUBLE',
                       'end_lat': 'DOUBLE', 'end_lng': 'DOUBLE'});
