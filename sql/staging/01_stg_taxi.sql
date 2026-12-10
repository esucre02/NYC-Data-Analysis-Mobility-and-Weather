-- Staging: TLC yellow + green trips, typed and renamed, no filtering yet.
CREATE OR REPLACE TABLE stg_yellow AS
SELECT
    'yellow_taxi'                        AS mode,
    VendorID::INT                        AS vendor_id,
    tpep_pickup_datetime::TIMESTAMP      AS pickup_at,
    tpep_dropoff_datetime::TIMESTAMP     AS dropoff_at,
    passenger_count::INT                 AS passenger_count,
    trip_distance::DOUBLE                AS distance_mi,
    PULocationID::INT                    AS pu_zone_id,
    DOLocationID::INT                    AS do_zone_id,
    payment_type::INT                    AS payment_type,
    fare_amount::DOUBLE                  AS fare_usd,
    tip_amount::DOUBLE                   AS tip_usd,
    total_amount::DOUBLE                 AS total_usd
FROM read_csv('${RAW}/yellow/*.csv.gz', union_by_name = true, header = true,
              types = {'store_and_fwd_flag': 'VARCHAR'});

CREATE OR REPLACE TABLE stg_green AS
SELECT
    'green_taxi'                         AS mode,
    VendorID::INT                        AS vendor_id,
    lpep_pickup_datetime::TIMESTAMP      AS pickup_at,
    lpep_dropoff_datetime::TIMESTAMP     AS dropoff_at,
    passenger_count::INT                 AS passenger_count,
    trip_distance::DOUBLE                AS distance_mi,
    PULocationID::INT                    AS pu_zone_id,
    DOLocationID::INT                    AS do_zone_id,
    payment_type::INT                    AS payment_type,
    fare_amount::DOUBLE                  AS fare_usd,
    tip_amount::DOUBLE                   AS tip_usd,
    total_amount::DOUBLE                 AS total_usd
FROM read_csv('${RAW}/green/*.csv.gz', union_by_name = true, header = true,
              types = {'store_and_fwd_flag': 'VARCHAR', 'ehail_fee': 'DOUBLE'});
