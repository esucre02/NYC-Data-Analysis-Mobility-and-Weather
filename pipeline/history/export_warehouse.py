"""Export the dbt warehouse tables to warehouse/ as Parquet (the published copy of the data in the repository).

Large origin-destination tables are split into one folder per year (Hive layout: year=2024/data_0.parquet).
Usage: python export_warehouse.py [path/to/warehouse.duckdb]
"""
import os
import sys

import duckdb

from common import DATA, ROOT

PARTITIONED = {"mart_od_month", "mart_station_od_month"}
SKIP_PREFIX = ("stg_weather_obs_stations",)   # raw three-station observations: rebuilt from NOAA, not published


def main(db):
    out = ROOT / "warehouse"
    con = duckdb.connect(str(db), read_only=True)
    tables = [t for (t,) in con.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'").fetchall()
              if not t.startswith(SKIP_PREFIX)]
    for t in sorted(tables):
        if t in PARTITIONED:   # rewrite only the years whose rows changed, so a monthly refresh touches one file
            years = [y for (y,) in con.execute(f"SELECT DISTINCT year(month) FROM {t} ORDER BY 1").fetchall()]
            for y in years:
                dest = out / t / f"year={y}" / "data_0.parquet"
                write(con, f"SELECT * FROM {t} WHERE year(month) = {y}", dest)
        else:
            write(con, f"SELECT * FROM {t}", out / f"{t}.parquet")
        print(t, con.execute(f"SELECT count(*) FROM {t}").fetchone()[0], flush=True)


def fingerprint(con, sql):
    return con.execute(f"SELECT count(*), sum(hash(columns(*))) FROM ({sql})").fetchone()


def write(con, sql, dest):
    """Write sql to dest unless dest already holds the same rows (an order-independent row hash)."""
    if dest.exists() and fingerprint(con, sql) == fingerprint(con, f"SELECT * FROM read_parquet('{dest}', hive_partitioning = false)"):
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY ({sql}) TO '{dest}' (FORMAT parquet, COMPRESSION zstd)")
    print("  wrote", dest.relative_to(ROOT), flush=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("NM_WAREHOUSE", DATA / "history.duckdb"))
