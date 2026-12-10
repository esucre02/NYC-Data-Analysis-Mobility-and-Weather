"""Build the 2009+ DuckDB warehouse (data/history.duckdb) from aggregates and weather, then run tests."""
import pathlib
import time

import duckdb

ROOT = pathlib.Path(__file__).resolve().parents[2]
VARS = {"RAW": str(ROOT / "data/raw"), "AGG": str(ROOT / "data/agg"),
        "START": "2009-01-01 00:00:00", "END": "2026-12-01 00:00:00"}

con = duckdb.connect(str(ROOT / "data/history.duckdb"))
con.execute("SET threads = 2; SET memory_limit = '4GB'")
for f in sorted((ROOT / "sql/history").glob("*.sql")):
    sql = f.read_text()
    for k, v in VARS.items():
        sql = sql.replace("${" + k + "}", v)
    t = time.time()
    con.execute(sql)
    print(f"{f.name} {time.time() - t:.1f}s")

TESTS = {
    "one weather row per hour": "SELECT count(*) - count(DISTINCT hour_local) FROM dim_weather_hour",
    "weather imputed hours < 2%": "SELECT (avg(temp_imputed::INT) >= 0.02)::INT FROM dim_weather_hour",
    "no null temperatures": "SELECT count(*) FROM dim_weather_hour WHERE temp_f IS NULL",
    "hourly mart sums to aggregates": "SELECT (SELECT sum(trips) FROM mart_hourly_mode) - (SELECT sum(trips) FROM fct_hourly WHERE hour_local < TIMESTAMP '${END}')",
    "zone mart sums to hourly (taxi/FHV)": "SELECT (abs((SELECT sum(trips) FROM mart_zone_month WHERE mode <> 'citi_bike') - (SELECT sum(trips) FROM fct_hourly WHERE mode <> 'citi_bike')) > 0)::INT",
    "over 10M trips": "SELECT (sum(trips) < 10000000)::INT FROM fct_hourly",
}
for name, q in TESTS.items():
    v = con.execute(q.replace("${END}", VARS["END"])).fetchall()[0][0]
    print(f"[{'PASS' if v == 0 else 'FAIL'}] {name}" + ("" if v == 0 else f" ({v})"))
print(con.execute("""SELECT mode, strftime(min(month), '%Y-%m') AS first_month, strftime(max(month), '%Y-%m') AS last_month,
                     count(DISTINCT month) AS n_months, sum(trips) AS trips FROM mart_zone_month GROUP BY 1 ORDER BY trips DESC""").df().to_string(index=False))
