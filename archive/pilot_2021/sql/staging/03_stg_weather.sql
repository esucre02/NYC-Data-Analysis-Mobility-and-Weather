-- Staging: NOAA Global Hourly (ISD) for Central Park (USAF-WBAN 725053-94728 = USW00094728).
-- ISD timestamps are UTC; observations are routine METARs (FM-15, ~:51) plus specials (FM-16).
-- Each observation is attributed to the nearest local clock hour (xx:51 -> next hour).
CREATE OR REPLACE TABLE stg_weather_obs AS
WITH raw AS (
    SELECT * FROM read_csv('${RAW}/weather/isd_72505394728_*.csv', all_varchar = true, header = true)
    WHERE trim(REPORT_TYPE) IN ('FM-15', 'FM-16')
), parsed AS (
    SELECT
        trim(REPORT_TYPE)                                              AS report_type,
        timezone('America/New_York', (DATE::TIMESTAMP) AT TIME ZONE 'UTC') AS obs_local,
        CASE WHEN split_part(TMP, ',', 1) <> '+9999' THEN split_part(TMP, ',', 1)::INT / 10.0 END AS temp_c,
        CASE WHEN split_part(DEW, ',', 1) <> '+9999' THEN split_part(DEW, ',', 1)::INT / 10.0 END AS dew_c,
        CASE WHEN split_part(WND, ',', 4) <> '9999' THEN split_part(WND, ',', 4)::INT / 10.0 END AS wind_ms,
        CASE WHEN split_part(AA1, ',', 1) = '01' AND split_part(AA1, ',', 2) <> '9999'
             THEN split_part(AA1, ',', 2)::INT / 10.0 END                AS precip_1h_mm,
        concat_ws('|', AU1, AU2, AW1, AW2, AW3, MW1)                     AS wx_codes,
        AU1, AU2, AW1, AW2, AW3, MW1
    FROM raw
)
SELECT
    *,
    date_trunc('hour', obs_local + INTERVAL 9 MINUTE)                    AS hour_local,
    -- snow: METAR AU precip code 03/04 (snow, snow grains), present-weather AW 70-79/85-87, MW 70-79/85-86
    (split_part(AU1, ',', 3) IN ('03', '04') OR split_part(AU2, ',', 3) IN ('03', '04')
      OR list_has_any([split_part(AW1, ',', 1), split_part(AW2, ',', 1), split_part(AW3, ',', 1)],
                      ['70','71','72','73','74','75','76','77','78','79','85','86','87'])
      OR split_part(MW1, ',', 1) IN ('70','71','72','73','74','75','76','77','78','79','85','86'))           AS is_snow_obs,
    (split_part(AU1, ',', 3) IN ('01', '02') OR split_part(AU2, ',', 3) IN ('01', '02')) AS is_rain_obs,
    split_part(AU1, ',', 3) = '06' OR split_part(AU1, ',', 3) = '07'    AS is_ice_obs
FROM parsed;

-- Daily snow depth on the ground (summary-of-day AJ1, cm).
CREATE OR REPLACE TABLE stg_weather_daily AS
SELECT
    -- SOD records are stamped 23:59 local (04:59/05:59 UTC next day): convert to the local date
    timezone('America/New_York', (DATE::TIMESTAMP) AT TIME ZONE 'UTC')::DATE AS obs_date,
    CASE WHEN split_part(AJ1, ',', 1) <> '9999' THEN split_part(AJ1, ',', 1)::INT END AS snow_depth_cm
FROM read_csv('${RAW}/weather/isd_72505394728_*.csv', all_varchar = true, header = true)
WHERE trim(REPORT_TYPE) = 'SOD';
