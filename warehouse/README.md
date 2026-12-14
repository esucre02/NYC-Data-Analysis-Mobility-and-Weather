# Data: the warehouse tables as Parquet

These are the processed tables behind every chart, model and map, exported from `data/history.duckdb`.
They cover **3.92 billion trips** (yellow and green taxi, Uber, Lyft, Juno/Via, Citi Bike), Jan 2009 to Nov 2026, and
NOAA Central Park hourly weather. Raw trip files (several GB a month) are not stored; `pipeline/history/process.py` downloads
and aggregates them again.

Query them directly, for example with DuckDB:
```sql
select mode, sum(trips) from 'warehouse/mart_zone_month.parquet' group by 1;
select * from read_parquet('warehouse/mart_od_month/*/*.parquet', hive_partitioning = true) where year = 2024 limit 10;
```

| Table | Rows | One row per | Columns |
|---|---:|---|---|
| `fct_hourly` | 545,998 | hour × mode | hour_local, mode, trips, sum_duration_min, sum_distance_mi |
| `mart_hourly_mode` | 547,080 | hour × mode, joined to weather (the elasticity model table) | hour_local, mode, trips, hour_of_day, dow, is_weekend_or_holiday, year, month, iso_week, date_local, temp_f, wind_ms, precip_mm, is_snow, precip_class, temp_bin, snow_depth_cm, temp_imputed, n_obs |
| `mart_zone_month` | 163,766 | month × mode × pickup taxi zone | month, mode, zone_id, trips |
| `mart_zone_hod_year` | 329,159 | year × mode × zone × hour of day | year, mode, zone_id, hod, trips |
| `mart_od_month/` | 20,581,053 | month × mode × pickup zone × drop-off zone (split by year) | month, mode, pu_zone, do_zone, trips, avg_duration_min, avg_distance_mi |
| `mart_station_month` | 192,148 | month × Citi Bike station | month, station_name, lat, lng, trips, member_trips |
| `mart_station_od_month/` | 15,712,069 | month × start station × end station (split by year) | month, start_name, end_name, trips, avg_duration_min |
| `dim_weather_hour` | 157,032 | hour (NYC local time) | hour_local, date_local, temp_f, wind_ms, precip_mm, is_snow, precip_class, temp_bin, snow_depth_cm, temp_imputed, n_obs |
| `stg_weather_obs` | 201,768 | NOAA observation | report_type, obs_local, temp_c, dew_c, wind_ms, precip_mm, au, wx, hour_local, is_snow_obs, is_rain_obs |
| `stg_snow_daily` | 6,540 | day | obs_date, snow_depth_cm |
| `dim_mode_window` | 6 | mode | mode, first_month, end_month |

Zone ids are TLC taxi zones (`web/data/taxi_zones.geojson`). Model results are in `analysis/output/`, and the smaller
page-ready datasets (monthly totals, zone activity, stations, weather effects) are in `web/data/`.
