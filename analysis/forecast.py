"""Next-day demand forecast per mode, with an honest rolling backtest.

Target: daily trips per mode (citywide), 2023-01 to 2026-10 test period.
Features: day of week, holiday/weekend flag, day of year, trips 1 and 7 days earlier, 7-day mean,
          and that day's weather (mean temperature, rain hours, heavy-rain hours, snow hours, snow depth, wind).
Weather is the *observed* weather, so this is an upper bound of what a forecast-based system would get.
Backtest: expanding window, refit every month, predict each day of the next month (no peeking).
Baselines: same day last week (seasonal naive), and the mean of the same weekday over the last 4 weeks.
Metric: MAPE and WAPE; also the error on the worst-weather days, where baselines struggle most.
"""
import pathlib, warnings, json
import duckdb, numpy as np, pandas as pd, lightgbm as lgb
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis" / "output" / "forecast"; OUT.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(ROOT / "data/history.duckdb"), read_only=True)
d = con.execute("""
  SELECT date_local AS day, mode, sum(trips) AS trips, max(dow) AS dow, max(is_weekend_or_holiday::INT) AS off,
         avg(temp_f) AS temp, sum((precip_class IN ('light_rain','moderate_rain','heavy_rain'))::INT) AS rain_h,
         sum((precip_class IN ('moderate_rain','heavy_rain'))::INT) AS heavy_h, sum((precip_class = 'snow')::INT) AS snow_h,
         max(snow_depth_cm) AS snow_depth, avg(wind_ms) AS wind
  FROM mart_hourly_mode WHERE date_local >= '2019-03-01' GROUP BY 1, 2 ORDER BY 2, 1""").df()
d["day"] = pd.to_datetime(d.day)
d = d[d["mode"].isin(["yellow_taxi", "uber", "lyft", "citi_bike", "green_taxi"])]
d = d[d.day < "2026-11-01"]
rows, preds = [], []
for mode, g in d.groupby("mode"):
    g = g.set_index("day").asfreq("D"); g["mode"] = mode
    g["trips"] = g.trips.fillna(0)
    g["lag1"] = g.trips.shift(1); g["lag7"] = g.trips.shift(7); g["mean7"] = g.trips.shift(1).rolling(7).mean()
    g["wk4"] = (g.trips.shift(7) + g.trips.shift(14) + g.trips.shift(21) + g.trips.shift(28)) / 4
    g["doy"] = g.index.dayofyear; g["t"] = np.arange(len(g))
    g = g.dropna(subset=["lag1", "lag7", "mean7", "wk4", "temp"])
    g = g[g.index >= "2020-07-01"]           # skip the COVID collapse in training
    F = ["dow", "off", "doy", "temp", "rain_h", "heavy_h", "snow_h", "snow_depth", "wind", "lag1", "lag7", "mean7", "wk4"]
    # model the ratio to last week's same day: stable across years and levels
    g["y"] = np.log(g.trips.clip(lower=1) / g.lag7.clip(lower=1))
    for m in pd.period_range("2023-01", "2026-10", freq="M"):
        tr = g[g.index < m.start_time]; te = g[(g.index >= m.start_time) & (g.index <= m.end_time)]
        if len(te) == 0:
            continue
        mdl = lgb.LGBMRegressor(n_estimators=400, learning_rate=0.03, num_leaves=31, min_child_samples=20, subsample=0.8,
                                subsample_freq=1, colsample_bytree=0.8, verbose=-1).fit(tr[F], tr.y)
        p = te.lag7 * np.exp(mdl.predict(te[F]))
        preds.append(pd.DataFrame({"day": te.index, "mode": mode, "actual": te.trips.values, "model": p.values,
                                   "naive7": te.lag7.values, "wk4": te.wk4.values, "rain_h": te.rain_h.values,
                                   "snow_h": te.snow_h.values, "heavy_h": te.heavy_h.values}))
P = pd.concat(preds)
# days with almost no recorded trips are data gaps (missing source days), not demand: excluded from scoring
gap = P.actual < 0.2 * P.groupby("mode").actual.transform("median")
print("excluded data-gap days:", P[gap].groupby("mode").size().to_dict())
P = P[~gap]
def score(x):
    r = {}
    for c in ("model", "naive7", "wk4"):
        r[f"mape_{c}"] = 100 * (abs(x[c] - x.actual) / x.actual).mean()
        r[f"wape_{c}"] = 100 * abs(x[c] - x.actual).sum() / x.actual.sum()
    return pd.Series(r)
P["bad_weather"] = (P.heavy_h >= 2) | (P.snow_h >= 2)
summary = P.groupby("mode").apply(score).round(2)
bad = P[P.bad_weather].groupby("mode").apply(score).round(2)
summary["mape_bad_weather_model"] = bad.mape_model; summary["mape_bad_weather_naive7"] = bad.mape_naive7
summary["improvement_vs_naive7_pct"] = (100 * (1 - summary.mape_model / summary.mape_naive7)).round(1)
summary["days"] = P.groupby("mode").size(); summary["bad_weather_days"] = P[P.bad_weather].groupby("mode").size()
summary.to_csv(OUT / "backtest_summary.csv"); P.round(1).to_csv(OUT / "backtest_predictions.csv", index=False)
print(summary.to_string())
fig, ax = plt.subplots(figsize=(11, 4))
s = P[(P["mode"] == "citi_bike") & (P.day >= "2025-04-01") & (P.day < "2025-08-01")]
ax.plot(s.day, s.actual, color="#222", lw=1.6, label="actual"); ax.plot(s.day, s.model, color="#1f77b4", lw=1.2, label="model")
ax.plot(s.day, s.naive7, color="#ff7f0e", lw=1, ls="--", label="same day last week")
for dday in s[s.bad_weather].day: ax.axvspan(dday, dday + pd.Timedelta(days=1), color="#9cf", alpha=0.35, lw=0)
ax.set_title("Citi Bike daily trips, backtest Apr-Jul 2025 (blue bands = heavy rain or snow days)"); ax.legend(fontsize=8)
plt.tight_layout(); plt.savefig(OUT / "citi_bike_backtest.png", dpi=130)
