"""Shared paths and helpers for the 2009+ history pipeline."""
import os
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
RULES = os.environ.get("NM_RULES", "v1")   # v1 = original cleaning, v2 = stricter rules + data-quality audit
AGG = DATA / ("agg" if RULES == "v1" else f"agg_{RULES}")   # per source-month aggregate parquet files
TMP = DATA / "tmp"            # transient downloads, deleted after each job
REF = DATA / "ref"
DONE = DATA / ("done" if RULES == "v1" else f"done_{RULES}")   # one marker file per finished job
LOG = DATA / "logs"
for p in (AGG, TMP, REF, DONE, LOG):
    p.mkdir(parents=True, exist_ok=True)

TLC = "https://d37ci6vzurychx.cloudfront.net/trip-data/{kind}_tripdata_{ym}.parquet"
CITIBIKE = "https://s3.amazonaws.com/tripdata/{key}"
NOAA = "https://noaa-global-hourly-pds.s3.amazonaws.com/{year}/72505394728.csv"

# Grid used to map raw coordinates to TLC taxi zones (0.001 deg ~ 85 m x 111 m).
CELL = 1000

HV_LICENSES = {"HV0003": "uber", "HV0005": "lyft", "HV0002": "other_app", "HV0004": "other_app"}

AGG_TABLES = ("hourly", "zone_hod", "od", "station", "station_od", "dq")


def download(url, dest, retries=4):
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    r = subprocess.run(["curl", "-sSfL", "--retry", str(retries), "--retry-all-errors", "-o", str(part), url],
                       capture_output=True, text=True)
    if r.returncode != 0:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"download failed {url}: {r.stderr.strip()[:200]}")
    part.rename(dest)
    return dest


def out_path(table, job):
    d = AGG / table
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{job}.parquet"


def threads():
    return max(1, int(os.environ.get("NM_THREADS", "2")))
