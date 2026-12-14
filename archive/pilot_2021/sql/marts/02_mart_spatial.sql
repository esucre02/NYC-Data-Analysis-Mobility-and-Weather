-- Marts for the map: activity and rain sensitivity by taxi zone and by Citi Bike station.
-- "Wet" = any rain hour (light or heavier); "dry" = dry hours. Rates are trips per hour of that type,
-- restricted to 7am-10pm and Apr-Jul so the dry/wet comparison is not driven by night or winter mix.
CREATE OR REPLACE TABLE mart_zone_activity AS
WITH base AS (
    SELECT t.mode, t.pu_zone_id AS zone_id, w.precip_class, hour(t.pickup_hour) AS hod, month(t.pickup_hour) AS mon
    FROM fct_trips t JOIN dim_weather_hour w ON w.hour_local = t.pickup_hour
    WHERE t.pu_zone_id IS NOT NULL
), hours AS (
    SELECT
        count(*) FILTER (WHERE precip_class = 'dry')                AS dry_hours,
        count(*) FILTER (WHERE precip_class LIKE '%rain')           AS wet_hours
    FROM dim_weather_hour
    WHERE hour(hour_local) BETWEEN 7 AND 22 AND month(hour_local) BETWEEN 4 AND 7
)
SELECT
    b.zone_id, b.mode,
    count(*)                                                         AS trips,
    count(*) FILTER (WHERE hod BETWEEN 7 AND 22 AND mon BETWEEN 4 AND 7 AND precip_class = 'dry') / any_value(h.dry_hours) AS dry_rate,
    count(*) FILTER (WHERE hod BETWEEN 7 AND 22 AND mon BETWEEN 4 AND 7 AND precip_class LIKE '%rain') / any_value(h.wet_hours) AS wet_rate
FROM base b CROSS JOIN hours h
GROUP BY ALL;

CREATE OR REPLACE TABLE mart_zone_hod AS
SELECT pu_zone_id AS zone_id, mode, hour(pickup_hour) AS hod, count(*) AS trips
FROM fct_trips WHERE pu_zone_id IS NOT NULL GROUP BY ALL;

CREATE OR REPLACE TABLE mart_station_activity AS
WITH hours AS (
    SELECT
        count(*) FILTER (WHERE precip_class = 'dry')      AS dry_hours,
        count(*) FILTER (WHERE precip_class LIKE '%rain') AS wet_hours
    FROM dim_weather_hour
    WHERE hour(hour_local) BETWEEN 7 AND 22 AND month(hour_local) BETWEEN 4 AND 7
), base AS (
    SELECT t.start_station_id AS station_id, t.rider_type, w.precip_class,
           hour(t.pickup_hour) AS hod, month(t.pickup_hour) AS mon
    FROM fct_trips t JOIN dim_weather_hour w ON w.hour_local = t.pickup_hour
    WHERE t.mode = 'citi_bike'
)
SELECT
    s.station_id, s.station_name, s.lat, s.lng, z.zone_id,
    count(*)                                                    AS trips,
    count(*) FILTER (WHERE rider_type = 'member')               AS member_trips,
    count(*) FILTER (WHERE hod BETWEEN 7 AND 22 AND mon BETWEEN 4 AND 7 AND precip_class = 'dry') / any_value(h.dry_hours) AS dry_rate,
    count(*) FILTER (WHERE hod BETWEEN 7 AND 22 AND mon BETWEEN 4 AND 7 AND precip_class LIKE '%rain') / any_value(h.wet_hours) AS wet_rate
FROM base b
JOIN dim_station s USING (station_id)
LEFT JOIN station_zone z USING (station_id)
CROSS JOIN hours h
GROUP BY ALL;
