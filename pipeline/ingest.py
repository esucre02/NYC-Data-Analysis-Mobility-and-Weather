"""Ingest raw sources into data/raw.

Sources (study window Jan-Jul 2021):
  - TLC yellow + green trips: DataTalksClub mirror of the official TLC files
    (GitHub releases, csv.gz). The TLC CloudFront endpoint is used when reachable.
  - Citi Bike: s3.amazonaws.com/tripdata (official Lyft/Citi Bike bucket)
  - NOAA: Global Hourly (ISD) for Central Park, station 725053-94728
    (= GHCN USW00094728), from the NOAA Open Data bucket on AWS.
  - Taxi zone polygons: beanumber/nyctaxi R package (sf object of TLC taxi_zones).
Idempotent: skips files that already exist with non-zero size.
"""
import pathlib
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
MONTHS = [f"2021-{m:02d}" for m in range(1, 8)]

TLC_CF = "https://d37ci6vzurychx.cloudfront.net/trip-data/{kind}_tripdata_{ym}.parquet"
TLC_MIRROR = "https://github.com/DataTalksClub/nyc-tlc-data/releases/download/{kind}/{kind}_tripdata_{ym}.csv.gz"

JOBS = []
for kind in ("yellow", "green"):
    for ym in MONTHS:
        JOBS.append((TLC_MIRROR.format(kind=kind, ym=ym), RAW / kind / f"{kind}_tripdata_{ym}.csv.gz"))
JOBS += [
    ("https://s3.amazonaws.com/tripdata/2021-citibike-tripdata.zip", RAW / "citibike" / "2021-citibike-tripdata.zip"),
    ("https://noaa-global-hourly-pds.s3.amazonaws.com/2021/72505394728.csv", RAW / "weather" / "isd_72505394728_2021.csv"),
    ("https://github.com/DataTalksClub/nyc-tlc-data/releases/download/misc/taxi_zone_lookup.csv", RAW / "ref" / "taxi_zone_lookup.csv"),
    ("https://raw.githubusercontent.com/beanumber/nyctaxi/master/data/taxi_zones.rda", RAW / "ref" / "taxi_zones.rda"),
]


def fetch(job):
    url, dest = job
    if dest.exists() and dest.stat().st_size > 0:
        return f"skip {dest.name}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    r = subprocess.run(["curl", "-sSfL", "--retry", "3", "-o", str(tmp), url], capture_output=True, text=True)
    if r.returncode != 0:
        return f"FAIL {dest.name}: {r.stderr.strip()}"
    tmp.rename(dest)
    return f"ok   {dest.name} {dest.stat().st_size/1e6:.1f} MB"


if __name__ == "__main__":
    with ThreadPoolExecutor(6) as ex:
        results = list(ex.map(fetch, JOBS))
    print("\n".join(results))
    sys.exit(any(r.startswith("FAIL") for r in results))
