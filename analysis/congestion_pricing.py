"""Did NYC congestion pricing (started 5 Jan 2025) change taxi, app-ride and bike trips, and trip speeds?

Design: difference-in-differences and event studies on TLC taxi zones, Jan 2022 to Oct 2026.
  Treated  = Manhattan taxi zones south of 60th St (the Congestion Relief Zone, CRZ).
  Controls = (a) Manhattan zones north of a buffer above 60th St, (b) Brooklyn, Queens and Bronx zones.
  Zones straddling the boundary (Lincoln Square, Lenox Hill, UES South), Central Park, Roosevelt Island
  and the airports are dropped.
Outcomes:
  1. Pickups per zone-month, by mode. Poisson pseudo-ML with zone and month fixed effects
     (PPML handles zeros and gives % effects), SEs clustered by zone.
  2. Trip speed (mph) on zone-pair routes: trips with both ends in the CRZ vs both ends in a control
     area. log(speed) on pair and month fixed effects, weighted by trips, SEs clustered by pair.
  3. Event studies (effect by month relative to Dec 2024) to check for pre-trends.
The fee is charged to vehicles entering the CRZ; TLC trips pay a per-trip surcharge ($0.75 taxi, $1.50 app ride).
"""
import json, pathlib, warnings
import duckdb, numpy as np, pandas as pd
import statsmodels.api as sm, statsmodels.formula.api as smf
import pyfixest as pf
from shapely.geometry import shape
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt

warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis" / "output" / "congestion_pricing"; OUT.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(ROOT / "data/history.duckdb"), read_only=True)

# ---- zone groups
g = json.load(open(ROOT / "web/data/taxi_zones.geojson"))
E, W = (-73.9580, 40.7597), (-73.9918, 40.7745)          # 60th St, east and west ends
side = lambda x, y: (W[0] - E[0]) * (y - E[1]) - (W[1] - E[1]) * (x - E[0])   # < 0 = north of 60th
DROP = {43, 140, 141, 142, 143, 202, 237, 1, 132, 138, 264, 265}
zones = {}
for f in g["features"]:
    p = f["properties"]
    if p["id"] in zones or p["id"] in DROP:
        continue
    c = shape(f["geometry"]).centroid
    if p["borough"] == "Manhattan":
        zones[p["id"]] = "crz" if side(c.x, c.y) > 0 else "manhattan_north"
    elif p["borough"] in ("Brooklyn", "Queens", "Bronx"):
        zones[p["id"]] = "outer"
zg = pd.DataFrame({"zone_id": list(zones), "group": list(zones.values())})
zg.to_csv(OUT / "zone_groups.csv", index=False)
print(zg.group.value_counts().to_dict())

START, END, POLICY = "2022-01-01", "2026-10-01", pd.Timestamp("2025-01-01")
MODES = {"yellow_taxi": ["yellow_taxi"], "app_rides": ["uber", "lyft"], "citi_bike": ["citi_bike"], "green_taxi": ["green_taxi"]}

zm = con.execute(f"SELECT month, mode, zone_id, trips FROM mart_zone_month WHERE month BETWEEN '{START}' AND '{END}'").df()
zm["month"] = pd.to_datetime(zm.month)

def ppml(d, formula, cluster):
    return smf.glm(formula, data=d, family=sm.families.Poisson()).fit(cov_type="cluster", cov_kwds={"groups": pd.factorize(d[cluster])[0]}, maxiter=200)

def panel(mode_list, control):
    d = zm[zm["mode"].isin(mode_list)].groupby(["month", "zone_id"], as_index=False).trips.sum()
    d = d.merge(zg, on="zone_id")
    d = d[d.group.isin(["crz", control])]
    full = pd.MultiIndex.from_product([sorted(d.month.unique()), sorted(d.zone_id.unique())], names=["month", "zone_id"])
    d = d.set_index(["month", "zone_id"]).trips.reindex(full, fill_value=0).reset_index().merge(zg, on="zone_id")
    # keep zones with real activity before the policy (avoids near-empty zones driving PPML)
    pre = d[d.month < POLICY].groupby("zone_id").trips.mean()
    d = d[d.zone_id.isin(pre[pre >= 30].index)]
    d["treat"] = (d.group == "crz").astype(int); d["post"] = (d.month >= POLICY).astype(int)
    d["tp"] = d.treat * d.post; d["m"] = d.month.dt.strftime("%Y-%m")
    d["rel"] = (d.month.dt.year - 2025) * 12 + d.month.dt.month - 1   # 0 = Jan 2025
    return d

rows, events = [], []
for name, ml in MODES.items():
    for control in ("manhattan_north", "outer"):
        d = panel(ml, control)
        if d.empty or d.treat.sum() == 0:
            continue
        d["tt"] = d.treat * d.rel / 12.0; d["moy"] = d.month.dt.month
        for spec, dd, form in (("2023-2025", d[(d.month >= "2023-01-01") & (d.month <= "2025-12-01")], "trips ~ tp + C(zone_id) + C(m)"),
                               ("2022-2026 + zone-group trend", d, "trips ~ tp + tt + C(zone_id) + C(m)"),
                               ("2023-2025 + area seasonality", d[(d.month >= "2023-01-01") & (d.month <= "2025-12-01")], "trips ~ tp + C(zone_id) + C(m) + C(treat):C(moy)")):
            f = ppml(dd, form, "zone_id")
            b, se = f.params["tp"], f.bse["tp"]
            rows.append({"outcome": "pickups", "mode": name, "control": control, "spec": spec, "zones_treated": dd[dd.treat == 1].zone_id.nunique(),
                         "zones_control": dd[dd.treat == 0].zone_id.nunique(), "pct": 100 * (np.exp(b) - 1),
                         "lo": 100 * (np.exp(b - 1.96 * se) - 1), "hi": 100 * (np.exp(b + 1.96 * se) - 1), "p": f.pvalues["tp"]})
        # event study, 6-month bins except the year around the policy, reference = Jul-Dec 2024
        d["bin"] = (np.floor(d.rel / 3) * 3).astype(int).clip(-36, 21)
        for k in sorted(d.bin.unique()):
            d[f"e{k}".replace("-", "m")] = ((d.bin == k) & (d.treat == 1)).astype(int)
        refs = {"em6", "em3"}
        terms = [f"e{k}".replace("-", "m") for k in sorted(d.bin.unique()) if f"e{k}".replace("-", "m") not in refs]
        fe = ppml(d, "trips ~ " + " + ".join(terms) + " + C(zone_id) + C(m)", "zone_id")
        for t in terms:
            k = int(t[1:].replace("m", "-"))
            events.append({"mode": name, "control": control, "quarter_from_jan2025": k // 3, "start_rel_month": k,
                           "pct": 100 * (np.exp(fe.params[t]) - 1), "lo": 100 * (np.exp(fe.params[t] - 1.96 * fe.bse[t]) - 1),
                           "hi": 100 * (np.exp(fe.params[t] + 1.96 * fe.bse[t]) - 1)})
        print(f"{name:12s} vs {control:15s} {rows[-3]['pct']:+6.1f}% / trend {rows[-2]['pct']:+6.1f}% / season {rows[-1]['pct']:+6.1f}% [{rows[-1]['lo']:+.1f}, {rows[-1]['hi']:+.1f}]", flush=True)

# ---- speed on zone-pair routes (taxi + app rides; bikes have no reliable distance)
od = con.execute(f"""SELECT month, pu_zone, do_zone, sum(trips) AS trips,
        sum(trips * avg_distance_mi) / sum(trips) AS dist, sum(trips * avg_duration_min) / sum(trips) AS dur
    FROM mart_od_month WHERE month BETWEEN '{START}' AND '{END}' AND mode IN ('yellow_taxi','uber','lyft')
      AND avg_distance_mi > 0 AND avg_duration_min > 0 GROUP BY ALL""").df()
od["month"] = pd.to_datetime(od.month)
gmap = dict(zip(zg.zone_id, zg.group))
od["g1"] = od.pu_zone.map(gmap); od["g2"] = od.do_zone.map(gmap)
od = od[(od.g1 == od.g2) & od.g1.notna() & (od.pu_zone != od.do_zone)]
od["mph"] = od.dist / (od.dur / 60)
od = od[(od.mph > 1) & (od.mph < 60) & (od.trips >= 20)]
od["pair"] = od.pu_zone.astype(str) + "-" + od.do_zone.astype(str)
series = (od.assign(w_d=od.dist * od.trips, w_t=od.dur * od.trips)
            .groupby(["month", "g1"]).agg(d=("w_d", "sum"), t=("w_t", "sum"), trips=("trips", "sum")).reset_index())
series["mph"] = series.d / (series.t / 60)
series.to_csv(OUT / "speed_by_month.csv", index=False)
for control in ("manhattan_north", "outer"):
    d = od[od.g1.isin(["crz", control])].copy()
    d["tp"] = ((d.g1 == "crz") & (d.month >= POLICY)).astype(int); d["m"] = d.month.dt.strftime("%Y-%m")
    d["ly"] = np.log(d.mph)
    d["rel"] = (d.month.dt.year - 2025) * 12 + d.month.dt.month - 1
    d["tt"] = (d.g1 == "crz") * d.rel / 12.0
    d["gm"] = d.g1 + "_" + d.month.dt.month.astype(str)
    for spec, dd, form in (("2023-2025", d[(d.month >= "2023-01-01") & (d.month <= "2025-12-01")], "ly ~ tp | pair + m"),
                           ("2022-2026 + zone-group trend", d, "ly ~ tp + tt | pair + m"),
                           ("2023-2025 + area seasonality", d[(d.month >= "2023-01-01") & (d.month <= "2025-12-01")], "ly ~ tp | pair + m + gm"),
                           ("2022-2026 + area seasonality + trend", d, "ly ~ tp + tt | pair + m + gm")):
        f = pf.feols(form, data=dd, weights="trips", vcov={"CRV1": "pair"})
        b, se = float(f.coef()["tp"]), float(f.se()["tp"])
        rows.append({"outcome": "speed_mph", "mode": "taxi_and_app", "control": control, "spec": spec, "zones_treated": dd[dd.g1 == "crz"].pair.nunique(),
                     "zones_control": dd[dd.g1 != "crz"].pair.nunique(), "pct": 100 * (np.exp(b) - 1),
                     "lo": 100 * (np.exp(b - 1.96 * se) - 1), "hi": 100 * (np.exp(b + 1.96 * se) - 1), "p": float(f.pvalue()["tp"])})
    # speed event study by quarter (reference: Oct-Dec 2024)
    d["q"] = np.where(d.g1 == "crz", (np.floor(d.rel / 3)).astype(int), -999)
    fe = pf.feols("ly ~ i(q, ref=-1) | pair + m", data=d[d.q.ne(-999) | (d.g1 != "crz")].assign(q=lambda x: x.q.where(x.q != -999, -1)), weights="trips", vcov={"CRV1": "pair"})
    for t, v in fe.coef().items():
        k = int(str(t).split("::")[-1].rstrip("]").split(".")[0]) if "::" in str(t) else None
        if k is None: continue
        sev = float(fe.se()[t])
        events.append({"mode": "speed", "control": control, "quarter_from_jan2025": k, "start_rel_month": 3 * k,
                       "pct": 100 * (np.exp(v) - 1), "lo": 100 * (np.exp(v - 1.96 * sev) - 1), "hi": 100 * (np.exp(v + 1.96 * sev) - 1)})
    print(f"speed        vs {control:15s} {rows[-1]['pct']:+6.1f}% [{rows[-1]['lo']:+.1f}, {rows[-1]['hi']:+.1f}]  pairs={rows[-1]['zones_treated']}/{rows[-1]['zones_control']}", flush=True)

res = pd.DataFrame(rows).round(3); res.to_csv(OUT / "did_results.csv", index=False)
ev = pd.DataFrame(events).round(3); ev.to_csv(OUT / "event_study.csv", index=False)

# ---- charts
fig, axes = plt.subplots(1, 4, figsize=(19, 4.2))
for ax, name in zip(axes, ["yellow_taxi", "app_rides", "citi_bike", "speed"]):
    for control, col in (("manhattan_north", "#1f77b4"), ("outer", "#ff7f0e")):
        e = ev[(ev["mode"] == name) & (ev.control == control)].sort_values("start_rel_month")
        x = e.start_rel_month + (0.4 if control == "outer" else -0.4)
        ax.errorbar(x, e.pct, yerr=[e.pct - e.lo, e.hi - e.pct], fmt="o", ms=3.5, color=col, capsize=2, label=f"vs {control.replace('_', ' ')}")
    ax.axhline(0, color="#888", lw=0.8); ax.axvline(-0.5, color="#c33", lw=1, ls="--")
    ax.set_title(name.replace("_", " ").title() + (": trip speed" if name == "speed" else ": pickups in the zone")); ax.set_xlabel("months from Jan 2025 (quarters)"); ax.set_ylabel("% vs control")
axes[0].legend(fontsize=8)
plt.tight_layout(); plt.savefig(OUT / "event_study.png", dpi=130)
fig, ax = plt.subplots(figsize=(9, 4))
for grp, col in (("crz", "#c33"), ("manhattan_north", "#1f77b4"), ("outer", "#ff7f0e")):
    s = series[series.g1 == grp]; ax.plot(s.month, s.mph, color=col, label={"crz": "Inside congestion zone", "manhattan_north": "Upper Manhattan", "outer": "Brooklyn, Queens, Bronx"}[grp])
ax.axvline(POLICY, color="#c33", ls="--", lw=1); ax.set_ylabel("average trip speed, mph"); ax.set_title("Taxi and app-ride speed, trips within each area"); ax.legend(fontsize=8)
plt.tight_layout(); plt.savefig(OUT / "speed.png", dpi=130)
print(res.to_string())
