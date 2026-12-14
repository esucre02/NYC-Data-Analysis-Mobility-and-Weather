"""Weather elasticity, version 2: checked for overdispersion and serial correlation.

Per mode and calendar year (hourly trips, same design as history_elasticity.py):
    trips ~ precip_class + temp_bin + snow_on_ground + wind + hour_of_day x daytype FE + ISO-week FE
Three fits are compared:
  A. Poisson QMLE, SEs clustered by date          (the original model)
  B. Poisson QMLE, SEs clustered by ISO week       (also covers multi-day weather spells)
  C. Negative binomial (NB2), alpha from the Cameron-Trivedi auxiliary regression, SEs clustered by ISO week
Diagnostics per fit: Pearson dispersion, residual lag-1 / lag-24 autocorrelation.
Pooling across years: random-effects meta-analysis (DerSimonian-Laird) instead of a fixed-effect
inverse-variance mean, because effects clearly change year to year (reported as tau and I^2).
"""
import json, pathlib, warnings, time
import duckdb, numpy as np, pandas as pd
import statsmodels.api as sm, statsmodels.formula.api as smf

warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis" / "output"; OUT.mkdir(parents=True, exist_ok=True)
df = duckdb.connect(str(ROOT / "data/history.duckdb"), read_only=True).execute("SELECT * FROM mart_hourly_mode").df()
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

def acf(r, lag):
    r = r - r.mean(); return float((r[lag:] * r[:-lag]).sum() / (r * r).sum())

rows, diag = [], []
t0 = time.time()
for (mode, year), g in df.groupby(["mode", "year"]):
    if len(g) < 2000 or g.trips.sum() < 50000:
        continue
    g = g.sort_values("hour_local").reset_index(drop=True)
    day = pd.factorize(g.date_local)[0]
    wk = pd.factorize(g.iso_week)[0]
    try:
        pois = smf.glm(FORMULA, data=g, family=sm.families.Poisson()).fit(maxiter=100)
        A = pois.get_robustcov_results if False else None
        fa = smf.glm(FORMULA, data=g, family=sm.families.Poisson()).fit(cov_type="cluster", cov_kwds={"groups": day}, maxiter=100)
        fb = smf.glm(FORMULA, data=g, family=sm.families.Poisson()).fit(cov_type="cluster", cov_kwds={"groups": wk}, maxiter=100)
        mu = pois.mu
        # Cameron-Trivedi: ((y-mu)^2 - y)/mu = alpha * mu + e
        aux = ((g.trips - mu) ** 2 - g.trips) / mu
        alpha = max(1e-8, float((aux * mu).sum() / (mu * mu).sum()))
        fc = smf.glm(FORMULA, data=g, family=sm.families.NegativeBinomial(alpha=alpha)).fit(cov_type="cluster", cov_kwds={"groups": wk}, maxiter=100)
    except Exception as ex:  # noqa: BLE001
        print("skip", mode, year, ex); continue
    pr = np.asarray(pois.resid_pearson)
    diag.append({"series": mode, "year": int(year), "hours": len(g),
                 "pearson_dispersion": float((pr ** 2).sum() / pois.df_resid), "nb_alpha": alpha,
                 "resid_acf_lag1": acf(pr, 1), "resid_acf_lag24": acf(pr, 24),
                 "aic_poisson": pois.aic, "aic_nb": fc.aic})
    for term, (grp, label) in TERMS.items():
        if term not in fa.params:
            continue
        for model, f in (("poisson_day", fa), ("poisson_week", fb), ("negbin_week", fc)):
            se = f.bse[term]
            if np.isfinite(se) and se > 0:
                rows.append({"model": model, "series": mode, "year": int(year), "group": grp, "term": label, "b": f.params[term], "se": se})
    print(f"{mode:12s} {year} disp={diag[-1]['pearson_dispersion']:.1f} alpha={alpha:.4f} acf1={diag[-1]['resid_acf_lag1']:.2f} {time.time()-t0:.0f}s", flush=True)

yr = pd.DataFrame(rows)
def dersimonian_laird(d):
    b, v = d.b.values, d.se.values ** 2; w = 1 / v; k = len(b)
    bf = (w * b).sum() / w.sum(); Q = (w * (b - bf) ** 2).sum()
    tau2 = max(0.0, (Q - (k - 1)) / (w.sum() - (w ** 2).sum() / w.sum())) if k > 1 else 0.0
    ws = 1 / (v + tau2); bre = (ws * b).sum() / ws.sum()
    return pd.Series({"b": bre, "se": np.sqrt(1 / ws.sum()), "tau": np.sqrt(tau2),
                      "i2": max(0.0, (Q - (k - 1)) / Q) if Q > 0 else 0.0, "years": k,
                      "b_fixed": bf, "se_fixed": np.sqrt(1 / w.sum())})
pooled = yr.groupby(["model", "series", "group", "term"]).apply(dersimonian_laird).reset_index()
pooled["year"] = 0
allr = pd.concat([yr, pooled[["model", "series", "group", "term", "b", "se", "year"]]])
for c, s in (("pct", 0), ("lo", -1.96), ("hi", 1.96)):
    allr[c] = 100 * (np.exp(allr.b + s * allr.se) - 1)
allr.round(4).to_csv(OUT / "elasticity_v2_all.csv", index=False)
pooled.round(4).to_csv(OUT / "elasticity_v2_pooled.csv", index=False)
pd.DataFrame(diag).round(4).to_csv(OUT / "elasticity_v2_diagnostics.csv", index=False)

# headline: the model used from now on is negbin_week with random-effects pooling
best = allr[allr.model == "negbin_week"].drop(columns=["model", "b", "se"]).round(2).sort_values(["series", "year", "group", "term"])
best.to_csv(OUT / "history_effects.csv", index=False)
code = pathlib.Path(__file__).read_text()
(ROOT / "web/data/weather_effects_history.json").write_text(json.dumps({
    "rows": best.to_dict(orient="records"),
    "meta": [{"label": "elasticity_v2.py", "value": code, "type": "code", "lang": "python"},
             {"label": "Model", "value": "Negative binomial (NB2) per mode and year, SEs clustered by ISO week; year 0 = random-effects pooled (DerSimonian-Laird)"}],
}))
print("done", time.time() - t0)
