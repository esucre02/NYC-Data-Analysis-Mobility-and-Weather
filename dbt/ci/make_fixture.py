"""Build the small CI sample: June 2024 aggregates for every source, and 2024 weather (about 10 MB).

CI runs the full dbt project (every model and test) on this sample instead of the 400 MB of real aggregates.
Usage: python dbt/ci/make_fixture.py   (after a full pipeline run)
"""
import pathlib
import shutil

ROOT = pathlib.Path(__file__).resolve().parents[2]
HERE = pathlib.Path(__file__).resolve().parent
AGG, RAW = ROOT / "data/agg_v2", ROOT / "data/raw"
MONTH = "2024-06"

shutil.rmtree(HERE / "agg", ignore_errors=True)
shutil.rmtree(HERE / "raw", ignore_errors=True)
n = 0
for table in AGG.iterdir():
    for f in table.glob(f"*{MONTH}*.parquet"):
        (HERE / "agg" / table.name).mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, HERE / "agg" / table.name / f.name)
        n += 1
(HERE / "raw/ghcnh").mkdir(parents=True)
for f in RAW.glob("ghcnh/GHCNh_*_2024.parquet"):
    shutil.copy2(f, HERE / "raw/ghcnh" / f.name)
(HERE / "raw/ghcnd").mkdir(parents=True)
lines = (RAW / "ghcnd/USW00094728.csv").read_text().split("\n")
(HERE / "raw/ghcnd/USW00094728.csv").write_text("\n".join([lines[0]] + [l for l in lines[1:] if ",2024" in l[:20]]) + "\n")
snwd = [l for l in lines if ",2024" in l[:20] and ",SNWD," in l]
(HERE / "raw/ghcnd/cp_2024.csv").write_text("\n".join(snwd[:5]) + "\n")   # the model also reads the headerless by-year extracts
print(n, "aggregate files copied")
