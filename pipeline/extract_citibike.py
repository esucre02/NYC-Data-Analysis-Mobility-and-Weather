"""Extract Jan-Jul 2021 monthly CSVs from the nested Citi Bike yearly zip."""
import pathlib
import zipfile
import io

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "raw" / "citibike" / "2021-citibike-tripdata.zip"
OUT = ROOT / "data" / "raw" / "citibike" / "csv"
MONTHS = [f"2021{m:02d}" for m in range(1, 8)]

OUT.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(SRC) as outer:
    for ym in MONTHS:
        inner_name = f"2021-citibike-tripdata/{ym}-citibike-tripdata.zip"
        if any(OUT.glob(f"{ym}*.csv")):
            print("skip", ym)
            continue
        with outer.open(inner_name) as f, zipfile.ZipFile(io.BytesIO(f.read())) as inner:
            for n in inner.namelist():
                base = pathlib.PurePosixPath(n).name
                if n.startswith("__MACOSX") or not base.endswith(".csv"):
                    continue
                # flatten and sanitise name: never trust archive paths
                dest = OUT / base.replace("/", "_")
                with inner.open(n) as src, open(dest, "wb") as dst:
                    while chunk := src.read(1 << 24):
                        dst.write(chunk)
                print("ok", dest.name, round(dest.stat().st_size / 1e6), "MB")
