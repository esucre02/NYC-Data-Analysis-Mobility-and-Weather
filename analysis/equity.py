"""Who gained and who lost service? Trips per resident by neighbourhood income, 2012 to 2025.

Income measure: HUD low/moderate-income share of residents per 2020 census tract (NYC Open Data qmcw-ur37,
'lomod_pct' = share of residents in households at or below 80% of area median income), joined to 2020 tract shapes
(63ge-mke6). Tracts are assigned to the TLC taxi zone containing their centroid; zone income = population-weighted share.
Zones are split into population-weighted quintiles (Q1 = lowest share of low/moderate-income residents = richest).
Outcomes per quintile and year: pickups per 1,000 residents by mode, and the app-ride share of car-hire trips.
Excludes airports and zones with under 1,000 residents.
"""
import json, os, pathlib
import duckdb, numpy as np, pandas as pd
from shapely.geometry import shape, Point
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt

ROOT = pathlib.Path(__file__).resolve().parents[1]
DB = os.environ.get("NM_DB", str(ROOT / "data/history.duckdb"))
OUT = ROOT / "analysis" / "output" / "equity"; OUT.mkdir(parents=True, exist_ok=True)
EQ = ROOT / "data/ref/equity"
cd = pd.read_csv(EQ / "cdbg_tracts.csv"); cd["boroct"] = cd.boroct.astype(str)
tr = json.load(open(EQ / "tracts_2020.geojson"))
zones = json.load(open(ROOT / "web/data/taxi_zones.geojson"))
zshapes = []
for f in zones["features"]:
    p = f["properties"]
    if p["borough"] in ("EWR",) or p["id"] in (1, 132, 138):
        continue
    zshapes.append((p["id"], p["borough"], shape(f["geometry"])))
rows = []
for f in tr["features"]:
    c = shape(f["geometry"]).representative_point()
    z = next((zid for zid, b, s in zshapes if s.contains(c)), None)
    rows.append({"boroct": str(f["properties"]["boroct2020"]), "zone_id": z})
t = pd.DataFrame(rows).merge(cd[["boroct", "totalpop", "lowmod_population"]], on="boroct").dropna(subset=["zone_id"])
z = t.groupby("zone_id", as_index=False)[["totalpop", "lowmod_population"]].sum()
z = z[z.totalpop >= 1000]; z["lowmod_pct"] = 100 * z.lowmod_population / z.totalpop
z = z.sort_values("lowmod_pct"); cum = z.totalpop.cumsum() / z.totalpop.sum()
z["quintile"] = np.minimum(5, (cum * 5).apply(np.ceil).astype(int)).clip(lower=1)
zn = {f["properties"]["id"]: (f["properties"]["zone"], f["properties"]["borough"]) for f in zones["features"]}
z["zone"] = z.zone_id.map(lambda i: zn[int(i)][0]); z["borough"] = z.zone_id.map(lambda i: zn[int(i)][1])
z.to_csv(OUT / "zone_income.csv", index=False)

con = duckdb.connect(DB, read_only=True)
zm = con.execute("SELECT year(month) AS year, mode, zone_id, sum(trips) AS trips FROM mart_zone_month WHERE year(month) BETWEEN 2012 AND 2025 GROUP BY ALL").df()
zm["group"] = zm["mode"].map({"yellow_taxi": "yellow_taxi", "green_taxi": "green_taxi", "uber": "app_rides", "lyft": "app_rides",
                              "other_app": "app_rides", "citi_bike": "citi_bike"})
d = zm.merge(z[["zone_id", "quintile", "totalpop", "borough"]], on="zone_id")
q = d.groupby(["year", "quintile", "group"], as_index=False).trips.sum()
pop = z.groupby("quintile").totalpop.sum()
q["per_1000"] = 1000 * q.trips / q.quintile.map(pop)
q.to_csv(OUT / "trips_per_resident_by_quintile.csv", index=False)
wide = q.pivot_table(index=["year", "quintile"], columns="group", values="per_1000").fillna(0)
wide["car_hire_total"] = wide[[c for c in ("yellow_taxi", "green_taxi", "app_rides") if c in wide]].sum(1)
wide["app_share_pct"] = 100 * wide.get("app_rides", 0) / wide.car_hire_total
wide.round(1).to_csv(OUT / "summary_wide.csv")
print(z.groupby("quintile").agg(zones=("zone_id", "count"), pop=("totalpop", "sum"), lowmod_pct=("lowmod_pct", "mean")).round(1))
print(wide.loc[[2014, 2019, 2025]].round(0).to_string())

fig, axes = plt.subplots(1, 3, figsize=(16, 4.3))
cols = plt.cm.viridis(np.linspace(0.05, 0.9, 5))
for ax, (var, title) in zip(axes, [("car_hire_total", "Taxi + app pickups per 1,000 residents"),
                                    ("app_share_pct", "App-ride share of car-hire trips, %"),
                                    ("citi_bike", "Citi Bike trips per 1,000 residents")]):
    for qi in range(1, 6):
        s = wide.xs(qi, level="quintile")[var]
        ax.plot(s.index, s.values, color=cols[qi - 1], lw=2, label=f"Q{qi}" + (" (richest)" if qi == 1 else " (poorest)" if qi == 5 else ""))
    ax.set_title(title); ax.set_yscale("log" if var == "car_hire_total" else "linear")
axes[0].legend(fontsize=8, title="income quintile")
plt.tight_layout(); plt.savefig(OUT / "equity.png", dpi=130)
