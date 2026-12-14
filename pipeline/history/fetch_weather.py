"""Download NOAA weather for the pipeline: GHCNh hourly (Central Park, JFK, LaGuardia) and GHCN-Daily snow depth.

Past years are downloaded once; the current and previous year are refreshed on every run, since NOAA keeps adding to them.
Usage: python fetch_weather.py [--first-year 2009]
"""
import argparse
import datetime as dt
import gzip
import io
import subprocess

from common import DATA, download

STATIONS = {"USW00094728": "Central Park", "USW00094789": "JFK", "USW00014732": "LaGuardia"}
GHCNH = "https://noaa-ghcnh-pds.s3.amazonaws.com/hourly/access/by-year/{y}/parquet/GHCNh_{s}_{y}.parquet"
GHCND_STATION = "https://noaa-ghcn-pds.s3.amazonaws.com/csv/by_station/USW00094728.csv"
GHCND_YEAR = "https://noaa-ghcn-pds.s3.amazonaws.com/csv.gz/by_year/{y}.csv.gz"
RAW = DATA / "raw"


def fetch_hourly(first_year, this_year):
    for y in range(first_year, this_year + 1):
        for s in STATIONS:
            dest = RAW / "ghcnh" / f"GHCNh_{s}_{y}.parquet"
            if dest.exists() and y < this_year - 1:
                continue
            try:
                download(GHCNH.format(y=y, s=s), dest)
                print("ghcnh", s, y, "ok", flush=True)
            except RuntimeError as ex:
                print("ghcnh", s, y, "missing", str(ex)[:80], flush=True)


def fetch_snow(this_year):
    """The by-station file lags by months; the by-year files fill the gap (filtered to Central Park while streaming)."""
    dest = download(GHCND_STATION, RAW / "ghcnd" / "USW00094728.csv")
    last = dest.read_text().rstrip().rsplit("\n", 1)[-1].split(",")[1]
    for y in range(int(last[:4]), this_year + 1):
        out = RAW / "ghcnd" / f"cp_{y}.csv"
        if out.exists() and y < this_year - 1:
            continue
        p = subprocess.run(["curl", "-sSfL", "--retry", "4", GHCND_YEAR.format(y=y)], capture_output=True, check=True)
        rows = [l for l in gzip.open(io.BytesIO(p.stdout), "rt") if l.startswith("USW00094728,")]
        out.write_text("".join(rows))
        print("ghcnd", y, len(rows), "rows", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--first-year", type=int, default=2009)
    a = ap.parse_args()
    year = dt.date.today().year
    fetch_hourly(a.first_year, year)
    fetch_snow(year)
