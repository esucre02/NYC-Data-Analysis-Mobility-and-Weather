"""Export the small, page-ready datasets the interactive map/findings page reads."""
import json
import pathlib
import shutil

import duckdb
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "data"
OUT.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(ROOT / "data/warehouse.duckdb"), read_only=True)

shutil.copy(ROOT / "data/ref/taxi_zones.geojson", OUT / "taxi_zones.geojson")

con.execute("""
    SELECT a.zone_id, z.zone, z.borough, a.mode, a.trips,
           round(a.dry_rate, 2) AS dry_rate, round(a.wet_rate, 2) AS wet_rate,
           CASE WHEN a.dry_rate >= 2 THEN round(100 * (a.wet_rate / a.dry_rate - 1), 1) END AS rain_change_pct
    FROM mart_zone_activity a JOIN dim_zone z USING (zone_id)
    ORDER BY a.mode, a.trips DESC
""").df().to_csv(OUT / "zone_activity.csv", index=False)

con.execute("""
    SELECT zone_id, mode, hod, trips FROM mart_zone_hod ORDER BY mode, zone_id, hod
""").df().to_csv(OUT / "zone_hour.csv", index=False)

con.execute("""
    SELECT station_id, station_name, round(lat, 5) AS lat, round(lng, 5) AS lng, zone_id, trips,
           round(member_trips / trips, 3) AS member_share,
           round(dry_rate, 3) AS dry_rate, round(wet_rate, 3) AS wet_rate,
           CASE WHEN dry_rate >= 0.5 THEN round(100 * (wet_rate / dry_rate - 1), 1) END AS rain_change_pct
    FROM mart_station_activity WHERE trips >= 100 ORDER BY trips DESC
""").df().to_csv(OUT / "stations.csv", index=False)

con.execute("""
    SELECT w.d AS date,
           (sum(trips) FILTER (WHERE mode = 'yellow_taxi'))::INT AS yellow_taxi,
           (sum(trips) FILTER (WHERE mode = 'green_taxi'))::INT  AS green_taxi,
           (sum(trips) FILTER (WHERE mode = 'citi_bike'))::INT   AS citi_bike,
           any_value(w.temp_f) AS temp_f, any_value(w.precip_mm) AS precip_mm,
           any_value(w.snow) AS snow, any_value(w.snow_depth_cm) AS snow_depth_cm
    FROM mart_hourly_mode m
    JOIN (SELECT date_local, strftime(date_local, '%Y-%m-%d') AS d, round(avg(temp_f), 1) AS temp_f,
                 round(sum(precip_mm), 1) AS precip_mm, bool_or(is_snow) AS snow, max(snow_depth_cm) AS snow_depth_cm
          FROM dim_weather_hour GROUP BY 1) w USING (date_local)
    GROUP BY w.d ORDER BY 1
""").df().to_csv(OUT / "daily.csv", index=False)

con.execute("""
    SELECT s.mode, s.raw_rows, f.clean_rows
    FROM (SELECT 'yellow_taxi' mode, count(*) raw_rows FROM stg_yellow UNION ALL
          SELECT 'green_taxi', count(*) FROM stg_green UNION ALL
          SELECT 'citi_bike', count(*) FROM stg_citibike) s
    JOIN (SELECT mode, count(*) clean_rows FROM fct_trips GROUP BY 1) f USING (mode)
    ORDER BY clean_rows DESC
""").df().to_csv(OUT / "trip_counts.csv", index=False)

# Model effects as JSON {rows, meta}: carries the model code so readers can audit it
eff = pd.read_csv(ROOT / "analysis/output/elasticity_effects.csv").round(2)
code = (ROOT / "analysis/elasticity.py").read_text()
(OUT / "weather_effects.json").write_text(json.dumps({
    "rows": eff.to_dict(orient="records"),
    "meta": [
        {"label": "elasticity.py", "value": code, "type": "code", "lang": "python"},
        {"label": "Input", "value": "mart_hourly_mode (5,088 hours x 3 modes) + fct_trips rider type"},
        {"label": "Model", "value": "Poisson GLM, hour-of-day x day-type and ISO-week fixed effects, SEs clustered by date"},
    ],
}))
for f in sorted(OUT.iterdir()):
    print(f"{f.name:24s} {f.stat().st_size/1e3:8.1f} KB")
