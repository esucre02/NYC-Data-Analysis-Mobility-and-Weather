"""Robustness check: does the rain effect depend on which weather station defines "rain"?

The main model classes each hour by Central Park alone. Here the class is the median of three stations
(Central Park, JFK, LaGuardia; snow when two report it), from dim_weather_hour_stations. Same NB2 model,
week-clustered errors and random-effects pooling as elasticity_v2.py; only the precipitation class changes.
Writes analysis/output/weather_robustness.csv.
"""
import os
import pathlib
import warnings

import duckdb
import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf

warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[1]
con = duckdb.connect(os.environ.get("NM_DB", str(ROOT / "data/history.duckdb")), read_only=True)
df = con.execute("""SELECT m.*, s.precip_class_city FROM mart_hourly_mode m
                    JOIN dim_weather_hour_stations s USING (hour_local)""").df()
df["snow_ground"] = (df.snow_depth_cm >= 2.5).astype(int)
df["hod_daytype"] = df.hour_of_day.astype(str) + np.where(df.is_weekend_or_holiday, "we", "wd")
LABEL = {"light_rain": "Light rain", "moderate_rain": "Moderate rain", "heavy_rain": "Heavy rain", "snow": "Snowing"}

rows = []
for (mode, year), g in df.groupby(["mode", "year"]):
    if len(g) < 2000 or g.trips.sum() < 50000:
        continue
    wk = pd.factorize(g.iso_week)[0]
    for source, col in (("central_park", "precip_class"), ("three_stations", "precip_class_city")):
        f = (f"trips ~ C({col}, Treatment('dry')) + C(temp_bin, Treatment('60-75F')) + snow_ground + wind_ms"
             " + C(hod_daytype) + C(iso_week)")
        try:
            pois = smf.glm(f, data=g, family=sm.families.Poisson()).fit(maxiter=100)
            mu = pois.mu
            alpha = max(1e-8, float((((g.trips - mu) ** 2 - g.trips) / mu * mu).sum() / (mu * mu).sum()))
            fit = smf.glm(f, data=g, family=sm.families.NegativeBinomial(alpha=alpha)).fit(
                cov_type="cluster", cov_kwds={"groups": wk}, maxiter=100)
        except Exception as ex:  # noqa: BLE001
            print("skip", mode, year, source, ex)
            continue
        for k, label in LABEL.items():
            t = f"C({col}, Treatment('dry'))[T.{k}]"
            if t in fit.params and np.isfinite(fit.bse[t]) and fit.bse[t] > 0:
                rows.append({"source": source, "series": mode, "year": int(year), "term": label, "b": fit.params[t], "se": fit.bse[t]})
    print(mode, year, flush=True)

yr = pd.DataFrame(rows)


def dl(d):
    b, v = d.b.values, d.se.values ** 2
    w = 1 / v
    bf = (w * b).sum() / w.sum()
    q = (w * (b - bf) ** 2).sum()
    tau2 = max(0.0, (q - (len(b) - 1)) / (w.sum() - (w ** 2).sum() / w.sum())) if len(b) > 1 else 0.0
    ws = 1 / (v + tau2)
    return pd.Series({"b": (ws * b).sum() / ws.sum(), "se": np.sqrt(1 / ws.sum()), "years": len(b)})


pooled = yr.groupby(["source", "series", "term"]).apply(dl).reset_index()
for c, s in (("pct", 0), ("lo", -1.96), ("hi", 1.96)):
    pooled[c] = 100 * (np.exp(pooled.b + s * pooled.se) - 1)
wide = pooled.pivot_table(index=["series", "term"], columns="source", values=["pct", "lo", "hi"]).round(1)
wide.columns = [f"{a}_{b}" for a, b in wide.columns]
wide = wide.reset_index()
wide.to_csv(ROOT / "analysis/output/weather_robustness.csv", index=False)
hours = con.execute("""SELECT precip_class_cp, precip_class_city, count(*) n FROM dim_weather_hour_stations
                       GROUP BY ALL ORDER BY n DESC""").df()
hours.to_csv(ROOT / "analysis/output/weather_station_agreement.csv", index=False)
print(wide.to_string(index=False))
