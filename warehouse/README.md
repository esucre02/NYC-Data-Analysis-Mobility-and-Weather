# Data: the warehouse tables as Parquet

The processed tables behind every chart, model and map, exported from the dbt warehouse (`data/history.duckdb`) by
`pipeline/history/export_warehouse.py`. They hold **4.45 billion cleaned trips** (4.53 billion raw records, 1.6% removed:
see [the data-quality report](../analysis/reports/data_quality.md)) from yellow and green taxis, Uber, Lyft, Via/Juno and
Citi Bike, January 2009 to October 2026, plus NOAA hourly weather. Raw trip files (several GB a month) are not stored;
`pipeline/history/process.py` downloads and aggregates them again, and the monthly GitHub Actions run adds new months.

Query them directly, for example with DuckDB:
```sql
select mode, sum(trips) from 'warehouse/mart_zone_month.parquet' group by 1;
select * from read_parquet('warehouse/mart_od_month/*/*.parquet', hive_partitioning = true) where year = 2024 limit 10;
```

| Table | Rows | One row per | Columns |
|---|---:|---|---|
| `fct_hourly` | 644,413 | hour × mode | hour_local, mode, trips, sum_duration_min, sum_distance_mi |
| `mart_hourly_mode` | 650,184 | hour × mode, joined to weather (the elasticity model table) | hour_local, mode, trips, hour_of_day, dow, is_weekend_or_holiday, year, month, iso_week, date_local, temp_f, wind_ms, precip_mm, is_snow, precip_class, temp_bin, snow_depth_cm, temp_imputed, n_obs |
| `mart_zone_month` | 193,681 | month × mode × pickup taxi zone | month, mode, zone_id, trips |
| `mart_zone_hod_year` | 389,823 | year × mode × zone × hour of day | year, mode, zone_id, hod, trips |
| `mart_od_month/` | 22,987,075 | month × mode × pickup zone × drop-off zone (split by year) | month, mode, pu_zone, do_zone, trips, avg_duration_min, avg_distance_mi |
| `mart_station_month` | 192,140 | month × Citi Bike station | month, station_name, lat, lng, trips, member_trips |
| `mart_station_od_month/` | 15,703,385 | month × start station × end station (split by year) | month, start_name, end_name, trips, avg_duration_min |
| `mart_data_quality` | 890 | source file × mode | raw_rows, one count per cleaning rule, duplicates, kept, removed_pct |
| `dim_weather_hour` | 157,032 | hour (NYC local time), Central Park | hour_local, date_local, temp_f, wind_ms, precip_mm, is_snow, precip_class, temp_bin, snow_depth_cm, temp_imputed, n_obs |
| `dim_weather_hour_stations` | 157,032 | hour: Central Park vs three-station (Central Park, JFK, LaGuardia) class | precip_class_cp, stations_reporting, precip_mm_median, precip_mm_max, jfk_mm, lga_mm, precip_class_city |
| `stg_weather_obs` | 201,768 | NOAA observation | report_type, obs_local, temp_c, dew_c, wind_ms, precip_mm, au, wx, hour_local, is_snow_obs, is_rain_obs |
| `stg_snow_daily` | 6,540 | day | obs_date, snow_depth_cm |
| `dim_mode_window` | 6 | mode | mode, first_month, end_month |

Trips per mode: yellow taxi 1.80B, Uber 1.61B, Lyft 538M, Citi Bike 337M, green taxi 82M, Via/Juno 81M.
App rides from 2015 to January 2019 come from TLC's base-level for-hire files (no drop-off, distance or fare);
from February 2019 from the high-volume files. Zone ids are TLC taxi zones (`web/data/taxi_zones.geojson`).
