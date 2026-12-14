"""Weather elasticity of hourly trips, every mode and every year 2009 onward.

Per mode and calendar year, Poisson GLM on hourly trips:
    trips ~ precip_class + temp_bin + snow_on_ground + wind
            + hour_of_day x weekend/holiday FE + ISO-week FE
SEs clustered by date. Yearly fits keep the design small and show how sensitivity
changes over time; the all-years figure is the inverse-variance weighted mean of
the yearly log effects. Effects are % change vs a dry, 60-75F hour.
"""
import json
import pathlib
import warnings

import duckdb
import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf

warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis" / "output"
OUT.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(ROOT / "data/history.duckdb"), read_only=True)
df = con.execute("SELECT * FROM mart_hourly_mode").df()
df["snow_ground"] = (df.snow_depth_cm >= 2.5).astype(int)
df["hod_daytype"] = df.hour_of_day.astype(str) + np.where(df.is_weekend_or_holiday, "we", "wd")

FORMULA = ("trips ~ C(precip_class, Treatment('dry')) + C(temp_bin, Treatment('60-75F'))"
           " + snow_ground + wind_ms + C(hod_daytype) + C(iso_week)")
TERMS = {
    "C(precip_class, Treatment('dry'))[T.light_rain]": ("precip", "Light rain"),
    "C(precip_class, Treatment('dry'))[T.moderate_rain]": ("precip", "Moderate rain"),
    "C(precip_class, Treatment('dry'))[T.heavy_rain]": ("precip", "Heavy rain"),
    "C(precip_class, Treatment('dry'))[T.snow]": ("precip", "Snowing"),
    "C(temp_bin, Treatment('60-75F'))[T.<32F]": ("temp", "<32F"),
    "C(temp_bin, Treatment('60-75F'))[T.32-45F]": ("temp", "32-45F"),
    "C(temp_bin, Treatment('60-75F'))[T.45-60F]": ("temp", "45-60F"),
    "C(temp_bin, Treatment('60-75F'))[T.75-85F]": ("temp", "75-85F"),
    "C(temp_bin, Treatment('60-75F'))[T.85F+]": ("temp", "85F+"),
    "snow_ground": ("other", "Snow on the ground"),
    "wind_ms": ("other", "Wind, per +1 m/s"),
}

rows = []
for (mode, year), g in df.groupby(["mode", "year"]):
    if len(g) < 2000 or g.trips.sum() < 50000:
        continue
    g = g.reset_index(drop=True)
    try:
        m = smf.glm(FORMULA, data=g, family=sm.families.Poisson()).fit(
            cov_type="cluster", cov_kwds={"groups": pd.factorize(g.date_local)[0]}, maxiter=100)
    except Exception as ex:  # noqa: BLE001
        print("skip", mode, year, ex)
        continue
    for term, (grp, label) in TERMS.items():
        if term in m.params and np.isfinite(m.bse[term]) and m.bse[term] > 0:
            rows.append({"series": mode, "year": int(year), "group": grp, "term": label,
                         "b": m.params[term], "se": m.bse[term], "hours": len(g)})
    print(f"{mode:12s} {year} hours={len(g)} trips={int(g.trips.sum()):,}", flush=True)

yr = pd.DataFrame(rows)
# pooled across years: inverse-variance weighted mean of log effects
pooled = (yr.assign(w=1 / yr.se ** 2, bw=lambda d: d.b / d.se ** 2)
            .groupby(["series", "group", "term"], as_index=False)
            .agg(bw=("bw", "sum"), w=("w", "sum"), years=("year", "nunique")))
pooled["b"] = pooled.bw / pooled.w
pooled["se"] = 1 / np.sqrt(pooled.w)
pooled["year"] = 0  # 0 = all years
eff = pd.concat([yr[["series", "year", "group", "term", "b", "se"]], pooled[["series", "year", "group", "term", "b", "se"]]])
eff["pct"] = 100 * (np.exp(eff.b) - 1)
eff["lo"] = 100 * (np.exp(eff.b - 1.96 * eff.se) - 1)
eff["hi"] = 100 * (np.exp(eff.b + 1.96 * eff.se) - 1)
eff = eff.drop(columns=["b", "se"]).round(2).sort_values(["series", "year", "group", "term"])
eff.to_csv(OUT / "history_effects.csv", index=False)
print(eff[eff.year == 0].pivot_table(index="term", columns="series", values="pct").round(1).to_string())
code = pathlib.Path(__file__).read_text()
(ROOT / "web/data").mkdir(parents=True, exist_ok=True)
(ROOT / "web/data/weather_effects_history.json").write_text(json.dumps({
    "rows": eff.to_dict(orient="records"),
    "meta": [{"label": "history_elasticity.py", "value": code, "type": "code", "lang": "python"},
             {"label": "Input", "value": "mart_hourly_mode: hourly trips per mode joined to Central Park GHCNh weather, 2009-2026"},
             {"label": "year = 0", "value": "all years pooled (inverse-variance weighted)"}],
}))
