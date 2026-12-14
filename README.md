# NYC Multimodal Urban Mobility & Weather Elasticity

An end-to-end data engineering and analytics project on **3.9 billion NYC trips from 2009 to 2026**: yellow and green taxis,
Uber, Lyft and Juno/Via (TLC FHVHV), and Citi Bike, joined to NOAA Central Park hourly weather. It ends in a full-screen,
TRON-styled interactive 3D map of every street and building in the city.

![Default view: Midtown in 3D](docs/screenshots/default_view.png)

## The 3D map
- Every street (381k edges, Overture Maps) carries modelled traffic routed on shortest street paths. Each one pulses like a heartbeat: busy streets beat fast, quiet ones slowly.
- Every building (Overture footprints and heights), streamed as tiles.
- Each mode has its own pulse colour, and selected modes blend.
- A glass side menu holds all controls. A borough picker flies to any of the five boroughs and filters stats and the top 15 routes.
- **Weather mode:** rain, snow, heat or cold rescale every street using the fitted weather elasticities for that mode and year. Rain and snow also fall across the city as animated neon streaks and drifting flakes, hidden behind buildings.
- **Time of day:** an hour slider with playback, based on each zone's hour-of-day profile.
- **Compare:** any two years, with streets coloured green for growth and red for decline.
- **Search:** any NYC street or taxi zone. The map flies to street level and highlights it.
- **Shareable links and saved views:** the link keeps the view. Views can be saved privately or shared.

| | |
|---|---|
| ![Street level](docs/screenshots/street_level.png) | ![Brooklyn](docs/screenshots/brooklyn.png) |
| ![Heavy rain scenario](docs/screenshots/weather_rain.png) | ![8 AM](docs/screenshots/hour_8am.png) |
| ![Compare with 2019](docs/screenshots/compare_2019.png) | ![Search Broadway](docs/screenshots/search_broadway.png) |
| ![Rain animation](docs/screenshots/rain_animation.png) | ![Snow animation](docs/screenshots/snow_animation.png) |

Live page (Claude artifact): https://claude.ai/artifact/SSmA4eTmPEpaepYxeN8gMk

Map code: `web/page2/index.html` (page, side menu, features) and `web/page2/map3d.js` (WebGL renderer).
## Analysis reports
- [Congestion pricing (Jan 2025): what changed in the zone](analysis/reports/congestion_pricing.md): difference-in-differences and event studies.
- [Weather elasticity, checked](analysis/reports/weather_elasticity.md): negative binomial, week-clustered errors, random-effects pooling.
- [Next-day demand forecast](analysis/reports/demand_forecast.md): LightGBM with a rolling monthly backtest against naive baselines.
- [Street model validation](analysis/reports/street_model_validation.md): modelled routes vs NYC DOT traffic counts.

## Where the data is
- **`warehouse/`**: every warehouse table as Parquet, 3.92 billion trips aggregated by hour, month, zone, route and station, plus hourly weather. See [warehouse/README.md](warehouse/README.md).
- **`web/data/`**: page-ready datasets (monthly trips by mode, zone activity, stations, top routes, weather effects, taxi-zone map).
- **`analysis/output/`**: weather-elasticity model results per mode and year.
- **`web/assets/`**: binary map data (streets, traffic per street, building tiles).

Raw monthly trip files and the DuckDB files (`data/`, about 9 GB) are not stored; `pipeline/history/process.py` rebuilds them.

## 2021 pilot pipeline

## Run
```
pip install duckdb pandas pyarrow rdata shapely statsmodels
python pipeline/ingest.py            # download raw files (~1.4 GB)
python -I pipeline/extract_citibike.py
python pipeline/build_zones.py       # taxi-zone polygons -> GeoJSON + dim_zone
python pipeline/run_models.py        # DuckDB: staging -> core -> marts + data tests
python analysis/elasticity.py        # Poisson weather-elasticity models
python analysis/export_web.py        # page-ready datasets in web/data
```

## Layout
- `pipeline/` ingest, extraction, zone geometry, model runner with dbt-style tests
- `sql/staging` typed raw sources (stg_yellow, stg_green, stg_citibike, stg_weather_obs, stg_weather_daily)
- `sql/core` dim_weather_hour, dim_station, fct_trips (unified trip fact), plus dim_zone/station_zone from Python
- `sql/marts` mart_hourly_mode (model table), mart_zone_activity, mart_zone_hod, mart_station_activity
- `analysis/` elasticity model and web export; `web/page` the interactive page source

## Sources
- TLC trip records: DataTalksClub GitHub mirror of the official TLC files (TLC CloudFront was unreachable from the build environment)
- Citi Bike: s3.amazonaws.com/tripdata/2021-citibike-tripdata.zip
- NOAA Global Hourly (ISD), station 725053-94728 (= USW00094728), AWS Open Data bucket noaa-global-hourly-pds
- Taxi zone polygons: beanumber/nyctaxi (sp object of the TLC taxi_zones shapefile)

## Data tests (all pass)
One row per weather hour; no null temperatures; <2% imputed hours; every trip joins to weather;
durations in bounds; >=10M rows; taxi pickups have zones; bike trips have stations; complete hour x mode grid; mart sums to fact.

## History pipeline, 2009 to 2026 (current)
3.92 billion trips: yellow taxi 1.81B (2009-01 to 2026-10), Uber 1.22B and Lyft 448M (2019-02+), Citi Bike 336M (2013-06 to 2026-11),
green taxi 82M (2014-01+), Juno/Via 20M (2019-02 to 2021-10).
```
python pipeline/history/build_cells.py          # 0.001-degree grid -> taxi zone (for coordinate-era data)
python pipeline/history/process.py --workers 2   # every source month: download -> DuckDB aggregates -> delete (resumable)
python pipeline/history/fetch_streets.py         # Overture Maps road segments for NYC
python pipeline/history/build_streets.py         # car/bike street graphs + display layer
python pipeline/history/build_paths.py           # shortest street paths for all 69k zone pairs
python pipeline/history/build_warehouse.py       # data/history.duckdb (weather + marts) + tests
python analysis/history_elasticity.py            # Poisson per mode-year, pooled
python pipeline/history/build_flows.py           # street heat per mode-year + top routes per mode-month
python analysis/export_history_web.py            # page files in web/data
python pipeline/history/fetch_buildings.py && python pipeline/history/build_buildings.py   # building tiles
python pipeline/history/build_flows_all.py && python pipeline/history/export_street_flow.py  # traffic on every street
python pipeline/history/export_map_extras.py     # street-to-zone and hour-of-day profiles (weather/time modes)
python pipeline/history/export_routes_boro.py    # top 15 routes per borough, mode and month
```
Weather: NOAA GHCNh hourly (Central Park USW00094728) + GHCN-Daily snow depth.
