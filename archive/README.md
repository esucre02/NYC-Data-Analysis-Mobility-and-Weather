# Archive

Kept for the record; nothing here is part of the current pipeline.

- `pilot_2021/`: the first version of the project, which modelled one year (2021) of taxi and Citi Bike trips
  against weather with a Poisson model, built from `pipeline/ingest.py` into `data/warehouse.duckdb`.
  The full 2009 to 2026 pipeline replaced it.
- `superseded/`: code replaced by newer versions in the main tree.
  - `build_warehouse.py` and `sql/history/` built `data/history.duckdb` from SQL files. The dbt project in `dbt/`
    replaces them; its tables were checked to match these row for row before the switch.
  - `history_elasticity.py` fitted Poisson models with day-clustered errors. `analysis/elasticity_v2.py` replaces it
    (negative binomial, week-clustered errors, random-effects pooling); see `analysis/reports/weather_elasticity.md`.
