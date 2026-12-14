# Next-day demand forecast, with an honest backtest

Code: [`analysis/forecast.py`](../forecast.py). Outputs: `analysis/output/forecast/`.

- **Target:** daily trips per mode, citywide. **Model:** LightGBM on the ratio to the same day last week, with calendar features,
  recent trips (1 and 7 days earlier, 7-day mean, 4-week same-weekday mean) and that day's weather.
- **Backtest:** expanding window from mid-2020, refitted every month, predicting every day of the next month, Jan 2023 to Oct 2026
  (about 1,400 days per mode). No future information is used except the weather (see caveat).
- **Baselines:** same day last week, and the mean of the same weekday over the last four weeks.

| Mode | MAPE model | MAPE same day last week | MAPE 4-week mean | Improvement vs last week | MAPE on heavy rain/snow days (model vs last week) |
|---|---:|---:|---:|---:|---|
| Citi Bike | 13.1% | 25.7% | 23.7% | 49% | 25.4% vs 63.6% |
| Uber | 4.1% | 7.0% | 6.5% | 41% | 6.4% vs 9.1% |
| Yellow taxi | 6.8% | 10.9% | 10.9% | 38% | 11.5% vs 16.1% |
| Lyft | 5.1% | 7.7% | 7.5% | 33% | 8.0% vs 10.7% |
| Green taxi | 7.9% | 9.2% | 8.6% | 14% | 12.3% vs 12.5% |

**Caveats.** The model uses the weather that actually happened, so real use with a weather *forecast* would be somewhat worse.
Holidays are only a weekend/holiday flag. 24 days with almost no recorded trips (gaps in the source files, 18 of them Citi Bike)
were excluded from scoring; see the [data-quality report](data_quality.md). Rerun on the cleaned (v2) data.
