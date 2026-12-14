"""Dagster orchestration for the NYC mobility + weather pipeline.

Asset graph:  NOAA weather ─┐
              Citi Bike list ─> trip aggregates ─> dbt models (staging -> core -> marts, with tests)
                                                    ├─> warehouse Parquet export
                                                    └─> analyses (elasticity, congestion pricing, forecast, equity) -> page datasets
Every step is incremental: process.py skips source months it has already aggregated, and NOAA years already
downloaded are kept, so the monthly run only downloads last month's files.

Run the UI:      dagster dev -f orchestration/definitions.py
Run everything:  dagster asset materialize -f orchestration/definitions.py --select '*'
"""
import os
import subprocess
import sys
from pathlib import Path

from dagster import (AssetExecutionContext, AssetKey, Definitions, MaterializeResult, ScheduleDefinition, asset,
                     define_asset_job)
from dagster_dbt import DbtCliResource, DbtProject, dbt_assets

ROOT = Path(__file__).resolve().parents[1]
HISTORY = ROOT / "pipeline" / "history"
ENV = {**os.environ, "NM_RULES": os.environ.get("NM_RULES", "v2")}
dbt_project = DbtProject(project_dir=ROOT / "dbt", profiles_dir=ROOT / "dbt")
dbt_project.prepare_if_dev()


def run(context, script, *args, cwd=HISTORY):
    """Run one pipeline script, streaming its output into the Dagster log; fail the asset if the script fails."""
    cmd = [sys.executable, str(script), *map(str, args)]
    context.log.info(" ".join(cmd))
    p = subprocess.Popen(cmd, cwd=cwd, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    tail = []
    for line in p.stdout:
        context.log.info(line.rstrip())
        tail = (tail + [line])[-20:]
    if p.wait():
        raise RuntimeError(f"{Path(script).name} failed:\n" + "".join(tail))
    return "".join(tail)


@asset(key=AssetKey(["raw", "noaa_weather"]), group_name="ingest", compute_kind="python",
       description="NOAA GHCNh hourly for Central Park, JFK and LaGuardia, and GHCN-Daily snow depth.")
def noaa_weather(context: AssetExecutionContext):
    run(context, HISTORY / "fetch_weather.py")


@asset(group_name="ingest", compute_kind="python", description="Adds newly published Citi Bike monthly files to the job list.")
def citibike_file_list(context: AssetExecutionContext):
    out = run(context, HISTORY / "discover_citibike.py")
    return MaterializeResult(metadata={"result": out.strip()[-200:]})


@asset(key=AssetKey(["raw", "trip_aggregates"]), deps=[citibike_file_list], group_name="ingest", compute_kind="duckdb",
       description="Downloads each TLC and Citi Bike file not yet processed, applies the cleaning rules, writes "
                   "per-month aggregates and a data-quality row, then deletes the raw file.")
def trip_aggregates(context: AssetExecutionContext):
    out = run(context, HISTORY / "process.py", "--workers", os.environ.get("NM_WORKERS", "2"))
    errors = [l for l in out.splitlines() if " error" in l]
    if errors:
        raise RuntimeError("some source files failed:\n" + "\n".join(errors))


@dbt_assets(manifest=dbt_project.manifest_path)
def warehouse_models(context: AssetExecutionContext, dbt: DbtCliResource):
    """dbt build: every model, then its tests; a failing test stops the downstream analyses."""
    yield from dbt.cli(["build"], context=context).stream()


MARTS = [AssetKey(t) for t in ("mart_hourly_mode", "mart_zone_month", "mart_zone_hod_year", "mart_od_month",
                               "mart_station_month", "mart_station_od_month", "mart_data_quality", "dim_weather_hour_stations")]


@asset(deps=MARTS, group_name="publish", compute_kind="parquet",
       description="Exports the warehouse tables to warehouse/ as Parquet, the copy published in the repository.")
def warehouse_parquet(context: AssetExecutionContext):
    run(context, HISTORY / "export_warehouse.py")


def analysis_asset(name, script, deps, description):
    @asset(name=name, deps=deps, group_name="analysis", compute_kind="python", description=description)
    def _a(context: AssetExecutionContext):
        run(context, ROOT / "analysis" / script, cwd=ROOT)
    return _a


weather_elasticity = analysis_asset("weather_elasticity", "elasticity_v2.py", [AssetKey("mart_hourly_mode")],
                                    "Negative binomial weather effects per mode and year, pooled by random effects.")
congestion_pricing = analysis_asset("congestion_pricing", "congestion_pricing.py",
                                    [AssetKey("mart_zone_month"), AssetKey("mart_od_month")],
                                    "Difference-in-differences of the Jan 2025 congestion charge.")
demand_forecast = analysis_asset("demand_forecast", "forecast.py", [AssetKey("mart_hourly_mode")],
                                 "LightGBM daily demand forecast with a rolling-origin backtest.")
equity = analysis_asset("equity", "equity.py", [AssetKey("mart_zone_month")], "Trips per resident by neighbourhood income quintile.")
page_datasets = analysis_asset("page_datasets", "export_history_web.py", [weather_elasticity, AssetKey("mart_zone_month")],
                               "Small JSON datasets behind the interactive page (web/data).")

monthly_refresh = define_asset_job("monthly_refresh", selection="*")

defs = Definitions(
    assets=[noaa_weather, citibike_file_list, trip_aggregates, warehouse_models, warehouse_parquet,
            weather_elasticity, congestion_pricing, demand_forecast, equity, page_datasets],
    jobs=[monthly_refresh],
    # TLC posts a month's files about two months later, usually mid-month; the 20th catches most releases.
    schedules=[ScheduleDefinition(job=monthly_refresh, cron_schedule="0 6 20 * *", execution_timezone="America/New_York")],
    resources={"dbt": DbtCliResource(project_dir=dbt_project)},
)
