# NYC mobility and weather, 2009 to 2026

Every recorded taxi, Uber, Lyft, Via/Juno and Citi Bike trip in New York City since 2009 (**4.53 billion raw records,
4.45 billion after cleaning**), joined to hourly weather from three NOAA stations, modelled, and drawn on an
interactive 3D map of every street and building in the city.

**[Open the live demo](https://esucre02.github.io/NYC-Data-Analysis-Mobility-and-Weather/)** (WebGL; desktop browser
recommended) and press *Take the 2-minute tour*. [Tour video (MP4)](docs/media/tour.mp4).

![The guided tour](docs/media/tour.gif)

## Findings
| Question | Answer | Report |
|---|---|---|
| Did congestion pricing (Jan 2025) change travel in the zone? | Citi Bike trips in the zone rose **about 10%** against Upper Manhattan, in every specification. The drop in app rides (−4.5%) disappears once pre-existing trends are allowed for. Traffic speeds rose about 2% at first; the gain had faded by 2026. | [congestion_pricing.md](analysis/reports/congestion_pricing.md) |
| How does weather change demand? | Heavy rain cuts Citi Bike trips by **68%** [64, 71] and raises Uber trips by **19%** [15, 23]. Yellow-taxi rain effects are not significant once the model is corrected for overdispersion and serial correlation. Holds with a three-station rain measure. | [weather_elasticity.md](analysis/reports/weather_elasticity.md) |
| Who gained service? | In 2012 the poorest fifth of neighbourhoods took **1/68th** of the taxi trips per resident of the richest fifth. App rides cut the gap to **1/3** by 2025, and make up 97% of car-hire trips there. Citi Bike stays concentrated in richer areas. | [equity.md](analysis/reports/equity.md) |
| Can daily demand be forecast? | LightGBM beats "same day last week" by 14-49% MAPE over a 46-month rolling backtest (Citi Bike 13% vs 26%), most on bad-weather days. | [demand_forecast.md](analysis/reports/demand_forecast.md) |
| How clean is the raw data? | 1.6% of rows removed, each traced to a file and a rule. Found 1.7M duplicated rows in Sept 2010 and a surge of fare-reversal rows in 2025. | [data_quality.md](analysis/reports/data_quality.md) |
| Does the street map show real traffic? | Only partly. Against 2,142 NYC DOT counted street-years, the modelled volumes rank-correlate at 0.36, and add little beyond road class (cross-validated R² 0.41 → 0.44). The map shows where TLC trips are routed, not total traffic. | [street_model_validation.md](analysis/reports/street_model_validation.md) |

These are associations and quasi-experimental estimates with stated assumptions, not proof of cause; each report lists its limits.

## Architecture
```
TLC trip files (557 months)  ─┐                                     ┌─ analyses: weather NB2 models, congestion DiD,
Citi Bike system data         ├─ process.py ── per-month aggregates ─┤  LightGBM backtest, equity, DOT validation
NOAA GHCNh (3 stations)       ┘  download → clean (7 logged rules)   └─ dbt warehouse (DuckDB, 17 tests) ─┬─ warehouse/ Parquet
                                 → DuckDB aggregate → delete raw                                         └─ web/data + map assets
Orchestration: Dagster asset graph (orchestration/definitions.py), monthly schedule
CI: GitHub Actions runs lint, dbt build and tests on a June 2024 sample, and builds the Docker image
Refresh: a monthly GitHub Actions run adds new months and commits the updated tables
```
- **Scale on one machine:** each raw month (up to 20M rows) is downloaded, cleaned and aggregated in DuckDB, then deleted,
  so the full history fits in under 1 GB of aggregates instead of the raw files. Resumable by design.
- **dbt** ([`dbt/`](dbt)): staging → core → marts with schema and data tests. The port was checked to reproduce the old
  SQL warehouse row for row before the switch, and its tests caught a real cleaning bug (see the data-quality report).
- **Dagster** ([`orchestration/definitions.py`](orchestration/definitions.py)): ingest, dbt models, export and analyses as one
  asset graph with lineage. `dagster dev -f orchestration/definitions.py` opens the UI.
- **Docker:** `docker build -t nyc-mobility .` then `docker run -v "$PWD/data:/app/data" nyc-mobility` runs a refresh.
- **Map:** WebGL from scratch (no map library): 381k street edges and 1.09M building footprints from Overture Maps,
  streamed as gzip tiles; modelled traffic per street from shortest-path routing of zone-to-zone flows.

## The map
- Every street pulses like a heartbeat: faster means busier. Each mode has its own colour, and selected modes blend.
- Borough picker, month slider with playback, hour of day, weather scenarios (driven by the fitted models) with rain and
  snow animation, year-to-year comparison, street search, shareable links and saved views.
- Guided tour through six findings. Colour-blind-safe palette (Okabe-Ito hues; growth and decline in blue and orange).

| | |
|---|---|
| ![Whole city](docs/screenshots/overview.png) | ![Yellow taxi, 2019 against 2012](docs/screenshots/compare_years.png) |
| ![Heavy rain scenario](docs/screenshots/weather_rain.png) | ![Story mode](docs/screenshots/story_mode.png) |
| ![Street level](docs/screenshots/street_level.png) | ![Search Broadway](docs/screenshots/search_broadway.png) |

## Where the data is
- [`warehouse/`](warehouse): every warehouse table as Parquet (hourly, zone, route, station and data-quality tables, weather).
- `analysis/output/`: model results behind each report. `web/data/` and `web/assets/`: the page's datasets and map tiles.
- Raw monthly files are not stored; the pipeline downloads them again.

## Run it
```
pip install -r requirements.txt
cd pipeline/history && NM_RULES=v2 python process.py --workers 3 && python fetch_weather.py && cd ../..
cd dbt && dbt build --profiles-dir . && cd ..          # warehouse + tests -> data/history.duckdb
python analysis/elasticity_v2.py                         # and the other scripts in analysis/
python web/build_demo.py site                            # the stand-alone demo in site/
```
Or run every step in order: `dagster job execute -f orchestration/definitions.py -j monthly_refresh`.
A full first run downloads every source file once (about an hour with 3 workers); later runs fetch only new months.
Map geometry (streets, buildings, routing) is built by the `build_*`, `fetch_*` and `export_*` scripts in `pipeline/history/`.

## Sources
NYC TLC trip records (yellow 2009+, green 2014+, for-hire base files 2015 to Jan 2019, high-volume for-hire Feb 2019+);
Citi Bike system data (2013+); NOAA GHCNh hourly (Central Park, JFK, LaGuardia) and GHCN-Daily snow depth; NYC DOT
automated traffic counts; HUD low/moderate-income tract data and 2020 census tracts (NYC Open Data); TLC taxi zones;
Overture Maps roads and buildings.

## Known limits
- App rides before February 2019 come from less detailed files, so app series have a definition break there.
- Street traffic on the map is modelled from routing, not measured; see the validation report.
- Completed trips reflect supply (drivers, docks) as well as demand.
- The first version of this project (one year, 2021) and replaced code are kept in [`archive/`](archive).
