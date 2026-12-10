"""Build the DuckDB warehouse: staging -> core -> marts, then run data tests.

Usage: python pipeline/run_models.py [--from staging|core|marts]
"""
import argparse
import pathlib
import time

import duckdb
import pandas as pd
from shapely import wkt
from shapely.geometry import Point
from shapely.strtree import STRtree

ROOT = pathlib.Path(__file__).resolve().parents[1]
SQL = ROOT / "sql"
DB = ROOT / "data" / "warehouse.duckdb"
VARS = {"RAW": str(ROOT / "data" / "raw"), "START": "2021-01-01 00:00:00", "END": "2021-08-01 00:00:00"}
LAYERS = ["staging", "core", "marts"]


def render(path):
    text = path.read_text()
    for k, v in VARS.items():
        text = text.replace("${" + k + "}", v)
    return text


def run_sql(con, path):
    t = time.time()
    con.execute(render(path))
    print(f"  {path.relative_to(SQL)} ({time.time() - t:.1f}s)")


def build_station_zone(con):
    """Point-in-polygon: assign each Citi Bike station to a TLC taxi zone (no spatial ext needed)."""
    zones = pd.read_parquet(ROOT / "data/ref/dim_zone.parquet")
    con.execute("CREATE OR REPLACE TABLE dim_zone AS SELECT * EXCLUDE (wkt) FROM read_parquet(?)",
                [str(ROOT / "data/ref/dim_zone.parquet")])
    geoms = [wkt.loads(w) for w in zones.wkt]
    tree = STRtree(geoms)
    st = con.execute("SELECT station_id, lat, lng FROM dim_station").df()
    out = []
    for r in st.itertuples():
        p = Point(r.lng, r.lat)
        hits = [i for i in tree.query(p) if geoms[i].contains(p)]
        if not hits:  # stations on a pier / shoreline edge -> nearest zone
            hits = [tree.nearest(p)]
        out.append((r.station_id, int(zones.zone_id.iloc[hits[0]])))
    df = pd.DataFrame(out, columns=["station_id", "zone_id"])
    con.execute("CREATE OR REPLACE TABLE station_zone AS SELECT * FROM df")
    print(f"  station_zone: {len(df)} stations assigned to zones")


TESTS = {
    "dim_weather_hour has one row per hour": "SELECT count(*) - count(DISTINCT hour_local) FROM dim_weather_hour",
    "dim_weather_hour has no null temps": "SELECT count(*) FROM dim_weather_hour WHERE temp_c IS NULL",
    "weather imputed hours < 2%": "SELECT (avg(temp_imputed::INT) >= 0.02)::INT FROM dim_weather_hour",
    "every trip hour joins to weather": "SELECT count(*) FROM fct_trips t ANTI JOIN dim_weather_hour w ON w.hour_local = t.pickup_hour",
    "trip durations within bounds": "SELECT count(*) FROM fct_trips WHERE duration_min < 1 OR duration_min > 180",
    "fct_trips >= 10M rows": "SELECT (count(*) < 10000000)::INT FROM fct_trips",
    "taxi pickups have zones": "SELECT count(*) FROM fct_trips WHERE mode <> 'citi_bike' AND pu_zone_id IS NULL",
    "bike trips have stations": "SELECT count(*) FROM fct_trips WHERE mode = 'citi_bike' AND start_station_id IS NULL",
    "hourly mart is complete grid": "SELECT count(*) - 3 * (SELECT count(*) FROM dim_weather_hour) FROM mart_hourly_mode",
    "hourly mart sums to fact": "SELECT (SELECT sum(trips) FROM mart_hourly_mode) - (SELECT count(*) FROM fct_trips)",
}


def run_tests(con):
    failed = 0
    for name, q in TESTS.items():
        v = con.execute(q).fetchall()[0][0]
        ok = v == 0
        failed += not ok
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + ("" if ok else f" (got {v})"))
    return failed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", default="staging", choices=LAYERS)
    args = ap.parse_args()
    con = duckdb.connect(str(DB))
    con.execute("SET preserve_insertion_order = false; SET threads = 4;")
    for layer in LAYERS[LAYERS.index(args.start):]:
        print(f"[{layer}]")
        files = sorted((SQL / layer).glob("*.sql"))
        for f in files:
            if layer == "core" and f.name.startswith("03_"):
                build_station_zone(con)
            run_sql(con, f)
    print("[tests]")
    failed = run_tests(con)
    print("[row counts]")
    print(con.execute("""
        SELECT s.mode, s.raw_rows, f.clean_rows, round(100 - 100.0 * f.clean_rows / s.raw_rows, 2) AS pct_dropped
        FROM (SELECT 'yellow_taxi' mode, count(*) raw_rows FROM stg_yellow UNION ALL
              SELECT 'green_taxi', count(*) FROM stg_green UNION ALL
              SELECT 'citi_bike', count(*) FROM stg_citibike) s
        JOIN (SELECT mode, count(*) clean_rows FROM fct_trips GROUP BY 1) f USING (mode)
        ORDER BY clean_rows DESC""").df().to_string(index=False))
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
