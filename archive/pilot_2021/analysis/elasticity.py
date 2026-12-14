"""Weather elasticity of hourly trip demand, by mode.

Model (per series), Poisson GLM on hourly trip counts:
    trips_h ~ precip_class + temp_bin + snow_on_ground + wind
              + hour_of_day x weekend/holiday FE + ISO-week FE
SEs clustered by calendar date. Effects reported as % change vs a dry, 60-75F,
no-snow-on-ground hour with the same hour-of-day/day-type in the same week.
Week FE absorb the 2021 reopening trend so weather is identified from
within-week variation.
"""
import json
import pathlib

import duckdb
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
import statsmodels.api as sm

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis" / "output"
OUT.mkdir(parents=True, exist_ok=True)

con = duckdb.connect(str(ROOT / "data/warehouse.duckdb"), read_only=True)
hourly = con.execute("SELECT * FROM mart_hourly_mode").df()

# extra series: Citi Bike members vs casual riders
riders = con.execute("""
    SELECT w.*, r.series, coalesce(c.trips, 0) AS trips
    FROM (SELECT DISTINCT * EXCLUDE (mode, trips, avg_duration_min, avg_distance_mi) FROM mart_hourly_mode) w
    CROSS JOIN (SELECT unnest(['citi_bike_member', 'citi_bike_casual']) AS series) r
    LEFT JOIN (SELECT pickup_hour, 'citi_bike_' || rider_type AS series, count(*) AS trips
               FROM fct_trips WHERE mode = 'citi_bike' GROUP BY ALL) c
      ON c.pickup_hour = w.hour_local AND c.series = r.series
""").df()
hourly["series"] = hourly["mode"]
data = pd.concat([hourly, riders], ignore_index=True)
data["snow_ground"] = (data.snow_depth_cm > 0).astype(int)
data["daytype"] = np.where(data.is_weekend_or_holiday, "we", "wd")
data["hod_daytype"] = data.hour_of_day.astype(str) + "_" + data.daytype

FORMULA = ("trips ~ C(precip_class, Treatment('dry')) + C(temp_bin, Treatment('60-75F'))"
           " + snow_ground + wind_ms + C(hod_daytype) + C(iso_week)")

LABELS = {
    "C(precip_class, Treatment('dry'))[T.light_rain]": ("precip", "Light rain (<2.5 mm/h)"),
    "C(precip_class, Treatment('dry'))[T.moderate_rain]": ("precip", "Moderate rain (2.5-7.6 mm/h)"),
    "C(precip_class, Treatment('dry'))[T.heavy_rain]": ("precip", "Heavy rain (>7.6 mm/h)"),
    "C(precip_class, Treatment('dry'))[T.snow]": ("precip", "Snowing"),
    "C(temp_bin, Treatment('60-75F'))[T.<32F]": ("temp", "<32F"),
    "C(temp_bin, Treatment('60-75F'))[T.32-45F]": ("temp", "32-45F"),
    "C(temp_bin, Treatment('60-75F'))[T.45-60F]": ("temp", "45-60F"),
    "C(temp_bin, Treatment('60-75F'))[T.75-85F]": ("temp", "75-85F"),
    "C(temp_bin, Treatment('60-75F'))[T.85F+]": ("temp", "85F+"),
    "snow_ground": ("other", "Snow on the ground"),
    "wind_ms": ("other", "Wind, per +1 m/s"),
}

rows, fits = [], {}
for series, df in data.groupby("series"):
    df = df.reset_index(drop=True)
    m = smf.glm(FORMULA, data=df, family=sm.families.Poisson()).fit(
        cov_type="cluster", cov_kwds={"groups": pd.factorize(df.date_local)[0]})
    fits[series] = m
    for term, (group, label) in LABELS.items():
        if term not in m.params:
            continue
        b, se = m.params[term], m.bse[term]
        rows.append({"series": series, "group": group, "term": label,
                     "pct": 100 * (np.exp(b) - 1),
                     "lo": 100 * (np.exp(b - 1.96 * se) - 1),
                     "hi": 100 * (np.exp(b + 1.96 * se) - 1),
                     "p": m.pvalues[term]})
    dev_r2 = 1 - m.deviance / m.null_deviance
    print(f"{series:18s} n={len(df)} pseudo-R2(deviance)={dev_r2:.3f}")

eff = pd.DataFrame(rows)
eff.to_csv(OUT / "elasticity_effects.csv", index=False)
piv = eff.pivot_table(index="term", columns="series", values="pct").round(1)
print(piv.to_string())

# Raw descriptive check: average trips/hour, 7am-10pm Apr-Jul, dry vs wet
desc = con.execute("""
    SELECT mode, precip_class, count(*) AS hours, round(avg(trips), 1) AS avg_trips_per_hour
    FROM mart_hourly_mode
    WHERE hour_of_day BETWEEN 7 AND 22 AND month BETWEEN 4 AND 7
    GROUP BY ALL ORDER BY mode, precip_class""").df()
print(desc.to_string(index=False))

# Headline numbers + daily series for the page
daily = con.execute("""
    SELECT date_local::VARCHAR AS d, mode, sum(trips) AS trips
    FROM mart_hourly_mode GROUP BY ALL ORDER BY 1""").df()
wday = con.execute("""
    SELECT date_local::VARCHAR AS d, round(avg(temp_f), 1) AS temp_f, round(sum(precip_mm), 1) AS precip_mm,
           bool_or(is_snow) AS snow, max(snow_depth_cm) AS snow_depth_cm
    FROM dim_weather_hour GROUP BY 1 ORDER BY 1""").df()
totals = con.execute("SELECT mode, count(*) n FROM fct_trips GROUP BY 1").df()
summary = {
    "window": "2021-01-01 to 2021-07-31",
    "totals": dict(zip(totals["mode"], totals.n.astype(int))),
    "effects": eff.round(2).to_dict(orient="records"),
    "descriptive": desc.to_dict(orient="records"),
    "daily": {m: g.trips.astype(int).tolist() for m, g in daily.groupby("mode")},
    "days": wday.d.tolist(),
    "weather_daily": wday.drop(columns="d").to_dict(orient="list"),
}
(OUT / "summary.json").write_text(json.dumps(summary, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
print("wrote", OUT / "summary.json")
