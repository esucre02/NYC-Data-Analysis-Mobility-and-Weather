"""Download one source file at a time, aggregate it with DuckDB, keep only aggregates.

Jobs: tlc:<kind>:<YYYY-MM> (kind = yellow | green | fhvhv) and citibike:<zip key>.
Run all pending jobs:  python process.py [--workers 2] [--only yellow,fhvhv] [--limit N]
Each finished job leaves data/done/<job>; re-running skips those, so it is resumable.
"""
import argparse
import datetime as dt
import io
import re
import shutil
import sys
import time
import traceback
import zipfile
from concurrent.futures import ProcessPoolExecutor, as_completed

import duckdb

from common import (AGG_TABLES, CITIBIKE, DONE, HV_LICENSES, LOG, REF, TLC, TMP, download, out_path)

FIRST = {"yellow": "2009-01", "green": "2014-01", "fhvhv": "2019-02"}
LAST = "2026-11"  # newest month to try; missing months are recorded as absent


def months(a, b):
    y, m = map(int, a.split("-"))
    Y, M = map(int, b.split("-"))
    while (y, m) <= (Y, M):
        yield f"{y}-{m:02d}"
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def month_bounds(ym):
    y, m = map(int, ym.split("-"))
    s = dt.datetime(y, m, 1)
    e = dt.datetime(y + (m == 12), 1 if m == 12 else m + 1, 1)
    return s.strftime("%Y-%m-%d %H:%M:%S"), e.strftime("%Y-%m-%d %H:%M:%S")


def connect():
    con = duckdb.connect()
    con.execute("SET threads = 2; SET memory_limit = '3500MB'; SET preserve_insertion_order = false;")
    con.execute(f"SET temp_directory = '{TMP}/duck'")
    con.execute(f"CREATE TABLE cell_zone AS SELECT * FROM read_parquet('{REF}/cell_zone.parquet')")
    return con


# ---------------------------------------------------------------- normalise each source to `trips`
def tlc_view(con, kind, path, ym):
    cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{path}')").fetchall()}
    if kind == "fhvhv":
        lic = " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in HV_LICENSES.items())
        sel = f"""
            CASE hvfhs_license_num {lic} ELSE 'other_app' END AS mode,
            pickup_datetime::TIMESTAMP AS pickup_at, dropoff_datetime::TIMESTAMP AS dropoff_at,
            trip_miles::DOUBLE AS distance_mi, PULocationID::INT AS pu_zone, DOLocationID::INT AS do_zone"""
    elif "PULocationID" in cols:
        p = "tpep" if kind == "yellow" else "lpep"
        sel = f"""
            '{kind}_taxi' AS mode,
            {p}_pickup_datetime::TIMESTAMP AS pickup_at, {p}_dropoff_datetime::TIMESTAMP AS dropoff_at,
            trip_distance::DOUBLE AS distance_mi, PULocationID::INT AS pu_zone, DOLocationID::INT AS do_zone"""
    else:  # 2009-2010 yellow: coordinates, string timestamps, two naming schemes
        if "Trip_Pickup_DateTime" in cols:
            pu, do, dist, plo, pla, dlo, dla = ("Trip_Pickup_DateTime", "Trip_Dropoff_DateTime", "Trip_Distance",
                                               "Start_Lon", "Start_Lat", "End_Lon", "End_Lat")
        else:
            pu, do, dist, plo, pla, dlo, dla = ("pickup_datetime", "dropoff_datetime", "trip_distance",
                                               "pickup_longitude", "pickup_latitude", "dropoff_longitude", "dropoff_latitude")
        con.execute(f"""
            CREATE OR REPLACE TEMP TABLE raw AS
            SELECT try_cast({pu} AS TIMESTAMP) AS pickup_at, try_cast({do} AS TIMESTAMP) AS dropoff_at,
                   {dist}::DOUBLE AS distance_mi,
                   round({pla} * 1000)::INT AS pla, round({plo} * 1000)::INT AS plo,
                   round({dla} * 1000)::INT AS dla, round({dlo} * 1000)::INT AS dlo
            FROM read_parquet('{path}')""")
        con.execute("""
            CREATE OR REPLACE TEMP VIEW trips AS
            SELECT 'yellow_taxi' AS mode, r.pickup_at, r.dropoff_at, r.distance_mi,
                   p.zone_id::INT AS pu_zone, d.zone_id::INT AS do_zone
            FROM raw r
            LEFT JOIN cell_zone p ON p.cell_lat = r.pla AND p.cell_lng = r.plo
            LEFT JOIN cell_zone d ON d.cell_lat = r.dla AND d.cell_lng = r.dlo""")
        return
    con.execute(f"CREATE OR REPLACE TEMP VIEW trips AS SELECT {sel} FROM read_parquet('{path}')")


def bike_view(con, csvs):
    files = "[" + ",".join(f"'{c}'" for c in csvs) + "]"
    con.execute(f"""CREATE OR REPLACE TEMP TABLE braw AS SELECT * FROM read_csv({files}, all_varchar = true,
                    normalize_names = true, union_by_name = true, header = true, ignore_errors = true)""")
    cols = {r[0] for r in con.execute("DESCRIBE braw").fetchall()}

    def pick(*names):
        found = [n for n in names if n in cols]
        return f"coalesce({', '.join(found)})" if found else "NULL"

    fmts = "['%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%d %H:%M:%S', '%m/%d/%Y %H:%M:%S', '%m/%d/%Y %H:%M', '%Y-%m-%d %H:%M']"
    con.execute(f"""
        CREATE OR REPLACE TEMP VIEW bnorm AS SELECT
            try_strptime({pick('started_at', 'starttime', 'start_time')}, {fmts}) AS pickup_at,
            try_strptime({pick('ended_at', 'stoptime', 'stop_time')}, {fmts}) AS dropoff_at,
            {pick('start_station_name')} AS start_name,
            {pick('end_station_name')} AS end_name,
            try_cast({pick('start_lat', 'start_station_latitude')} AS DOUBLE) AS slat,
            try_cast({pick('start_lng', 'start_station_longitude')} AS DOUBLE) AS slng,
            try_cast({pick('end_lat', 'end_station_latitude')} AS DOUBLE) AS elat,
            try_cast({pick('end_lng', 'end_station_longitude')} AS DOUBLE) AS elng,
            CASE lower({pick('member_casual', 'usertype', 'user_type')})
                 WHEN 'subscriber' THEN 'member' WHEN 'member' THEN 'member'
                 WHEN 'customer' THEN 'casual' WHEN 'casual' THEN 'casual' END AS rider_type
        FROM braw""")
    con.execute("""
        CREATE OR REPLACE TEMP VIEW trips AS
        SELECT 'citi_bike' AS mode, b.pickup_at, b.dropoff_at,
               2 * 3958.8 * asin(sqrt(pow(sin(radians(b.elat - b.slat) / 2), 2) +
                   cos(radians(b.slat)) * cos(radians(b.elat)) * pow(sin(radians(b.elng - b.slng) / 2), 2))) AS distance_mi,
               p.zone_id::INT AS pu_zone, d.zone_id::INT AS do_zone,
               b.start_name, b.end_name, b.slat, b.slng, b.elat, b.elng, b.rider_type
        FROM bnorm b
        LEFT JOIN cell_zone p ON p.cell_lat = round(b.slat * 1000)::INT AND p.cell_lng = round(b.slng * 1000)::INT
        LEFT JOIN cell_zone d ON d.cell_lat = round(b.elat * 1000)::INT AND d.cell_lng = round(b.elng * 1000)::INT
        WHERE b.slat BETWEEN 40.4 AND 41.0 AND b.slng BETWEEN -74.3 AND -73.6""")


# ---------------------------------------------------------------- shared cleaning + aggregation
def aggregate(con, job, ym, bike=False):
    s, e = month_bounds(ym)
    taxi_rules = "" if bike else "AND distance_mi > 0 AND distance_mi <= 100 AND pu_zone BETWEEN 1 AND 263"
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE clean AS
        SELECT *, date_diff('second', pickup_at, dropoff_at) / 60.0 AS duration_min
        FROM trips
        WHERE pickup_at >= TIMESTAMP '{s}' AND pickup_at < TIMESTAMP '{e}'
          AND date_diff('second', pickup_at, dropoff_at) BETWEEN 60 AND 10800 {taxi_rules}""")
    n = con.execute("SELECT count(*) FROM clean").fetchall()[0][0]
    month = f"DATE '{ym}-01'"
    q = {
        "hourly": f"""SELECT date_trunc('hour', pickup_at) AS hour_local, mode, count(*)::INT AS trips,
                       sum(duration_min) AS sum_duration_min, sum(distance_mi) AS sum_distance_mi
                      FROM clean GROUP BY ALL""",
        "zone_hod": f"""SELECT {month} AS month, mode, pu_zone::SMALLINT AS zone_id, hour(pickup_at)::TINYINT AS hod,
                         (isodow(pickup_at) >= 6) AS weekend, count(*)::INT AS trips
                        FROM clean WHERE pu_zone IS NOT NULL GROUP BY ALL""",
        "od": f"""SELECT {month} AS month, mode, pu_zone::SMALLINT AS pu_zone, do_zone::SMALLINT AS do_zone,
                   count(*)::INT AS trips, sum(duration_min) AS sum_duration_min, sum(distance_mi) AS sum_distance_mi
                  FROM clean WHERE pu_zone IS NOT NULL AND do_zone IS NOT NULL GROUP BY ALL""",
    }
    if bike:
        q["station"] = f"""SELECT {month} AS month, start_name AS station_name, median(slat) AS lat, median(slng) AS lng,
                            count(*)::INT AS trips, count(*) FILTER (WHERE rider_type = 'member')::INT AS member_trips
                           FROM clean WHERE start_name IS NOT NULL GROUP BY ALL"""
        q["station_od"] = f"""SELECT {month} AS month, start_name, end_name, count(*)::INT AS trips,
                               sum(duration_min) AS sum_duration_min
                              FROM clean WHERE start_name IS NOT NULL AND end_name IS NOT NULL
                              GROUP BY ALL HAVING count(*) >= 5"""
    for table, sql in q.items():
        con.execute(f"COPY ({sql}) TO '{out_path(table, job)}' (FORMAT parquet, COMPRESSION zstd)")
    return n


# ---------------------------------------------------------------- jobs
def run_tlc(kind, ym):
    job = f"{kind}_{ym}"
    path = TMP / f"{job}.parquet"
    try:
        download(TLC.format(kind=kind, ym=ym), path)
    except RuntimeError as ex:
        if "403" in str(ex) or "404" in str(ex):
            return job, "absent", 0
        raise
    con = connect()
    try:
        tlc_view(con, kind, path, ym)
        n = aggregate(con, job, ym)
    finally:
        con.close()
        path.unlink(missing_ok=True)
    return job, "ok", n


MONTH_RE = re.compile(r"(20\d{2})(\d{2})-citibike-tripdata")


def process_month(ym, files, job_results):
    full = [b for b in files if re.fullmatch(r"\d{6}-citibike-tripdata\.csv", b)]
    chosen = full if full else sorted(files)    # prefer the single full-month file when both exist
    d = TMP / f"cb_{ym}"
    d.mkdir(exist_ok=True)
    paths = []
    try:
        for i, b in enumerate(chosen):
            p = d / f"part{i}.csv"
            with files[b]() as src, open(p, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 24)
            paths.append(str(p))
        con = connect()
        try:
            bike_view(con, paths)
            job_results.append((ym, aggregate(con, f"citibike_{ym}", ym, bike=True)))
        finally:
            con.close()
    finally:
        shutil.rmtree(d, ignore_errors=True)


def process_zip(zf, results, tag="z"):
    """Process the CSVs of one zip by month; nested zips are spilled to disk and processed in turn."""
    by_month = {}
    for n in zf.namelist():
        base = n.rsplit("/", 1)[-1]
        if n.startswith("__MACOSX") or base.startswith(".") or base.startswith("JC"):
            continue
        if base.endswith(".zip"):
            tmpzip = TMP / f"inner_{tag}_{base}"
            with zf.open(n) as src, open(tmpzip, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 24)
            try:
                with zipfile.ZipFile(tmpzip) as inner:
                    process_zip(inner, results, tag + "i")
            finally:
                tmpzip.unlink(missing_ok=True)
        elif base.endswith(".csv"):
            m = MONTH_RE.search(base)
            if m:
                by_month.setdefault(f"{m.group(1)}-{m.group(2)}", {})[base] = (lambda zf=zf, n=n: zf.open(n))
    for ym, files in sorted(by_month.items()):
        process_month(ym, files, results)


def run_citibike(key):
    job = "citibike_" + key.replace("-citibike-tripdata.zip", "")
    zpath = TMP / key
    if not zpath.exists():
        download(CITIBIKE.format(key=key), zpath)
    results = []
    try:
        with zipfile.ZipFile(zpath) as zf:
            process_zip(zf, results)
    finally:
        zpath.unlink(missing_ok=True)
    return job, "ok", sum(n for _, n in results)


def run(job):
    t = time.time()
    try:
        src, *rest = job.split(":")
        if src == "tlc":
            name, status, n = run_tlc(*rest)
        else:
            name, status, n = run_citibike(rest[0])
        (DONE / job.replace(":", "_")).write_text(f"{status} {n}\n")
        return job, status, n, time.time() - t
    except Exception:
        return job, "error: " + traceback.format_exc()[-400:], 0, time.time() - t


def all_jobs(citibike_keys):
    jobs = []
    for kind, first in FIRST.items():
        jobs += [f"tlc:{kind}:{ym}" for ym in months(first, LAST)]
    jobs += [f"citibike:{k}" for k in citibike_keys]
    return jobs


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--only", default="")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    keys = [l.split()[0] for l in (REF / "citibike_keys.txt").read_text().split("\n") if l.strip()]
    jobs = [j for j in all_jobs(keys) if not (DONE / j.replace(":", "_")).exists()]
    if a.only:
        jobs = [j for j in jobs if any(f":{o}" in j or j.startswith(o) for o in a.only.split(","))]
    if a.limit:
        jobs = jobs[: a.limit]
    print(f"{len(jobs)} jobs pending", flush=True)
    log = open(LOG / "process.log", "a")
    with ProcessPoolExecutor(a.workers) as ex:
        futs = [ex.submit(run, j) for j in jobs]
        for f in as_completed(futs):
            job, status, n, secs = f.result()
            line = f"{dt.datetime.now():%H:%M:%S} {job:32s} {status[:300]:10s} {n:>12,} rows {secs:6.0f}s"
            print(line, flush=True)
            log.write(line + "\n")
            log.flush()
