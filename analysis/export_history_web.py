"""Page-ready files for the 2009+ map and findings page (web/data)."""
import json
import pathlib
import shutil

import duckdb
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / "web/data"
con = duckdb.connect(str(ROOT / "data/history.duckdb"), read_only=True)

shutil.copy(ROOT / "data/ref/taxi_zones.geojson", WEB / "taxi_zones.geojson")

# zone pickups per mode-month, as dense arrays indexed by zone id (0..263)
zm = con.execute("SELECT strftime(month, '%Y-%m') AS m, mode, zone_id, trips FROM mart_zone_month WHERE zone_id BETWEEN 1 AND 263").df()
out = {}
for (mode, m), g in zm.groupby(["mode", "m"]):
    arr = np.zeros(264, dtype=np.int64)
    arr[g.zone_id.to_numpy()] = g.trips.to_numpy()
    out.setdefault(mode, {})[m] = arr.tolist()
(WEB / "zone_month.json").write_text(json.dumps({"index": "zone id (0 unused)", "modes": out}, separators=(",", ":")))

con.execute("""
    COPY (SELECT strftime(month, '%Y-%m') AS month, mode, sum(trips)::BIGINT AS trips
          FROM mart_zone_month GROUP BY ALL ORDER BY 1, 2)
    TO '{p}' (HEADER)""".format(p=WEB / "monthly_trips.csv"))

con.execute("""
    COPY (SELECT mode, sum(trips)::BIGINT AS trips, strftime(min(month), '%Y-%m') AS first_month,
                 strftime(max(month), '%Y-%m') AS last_month
          FROM mart_zone_month GROUP BY 1 ORDER BY trips DESC)
    TO '{p}' (HEADER)""".format(p=WEB / "mode_totals.csv"))

con.execute("""
    COPY (SELECT year(month) AS year, station_name, round(median(lat), 5) AS lat, round(median(lng), 5) AS lng,
                 sum(trips)::BIGINT AS trips, round(sum(member_trips) / sum(trips), 3) AS member_share
          FROM mart_station_month GROUP BY ALL HAVING sum(trips) >= 500 ORDER BY 1, trips DESC)
    TO '{p}' (HEADER)""".format(p=WEB / "stations_year.csv"))

for f in sorted(WEB.iterdir()):
    print(f"{f.name:32s} {f.stat().st_size / 1e6:6.2f} MB")
