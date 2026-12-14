"""Validate the modelled street traffic against NYC DOT Automated Traffic Recorder (ATR) counts.

The map's street traffic is *modelled*: every TLC trip (taxi and app rides) is routed on the shortest street path
between sampled points in its pickup and drop-off zones. DOT's ATR counts measure *all* vehicles on sampled segments.
TLC trips are only part of traffic, so levels differ; the test is whether the model ranks streets correctly.

Steps: aggregate ATR 15-minute counts to average daily traffic (ADT) per segment and year (both directions summed),
snap each ATR point to the nearest drivable street edge within 40 m (preferring a matching street name), and compare
with the modelled TLC vehicles per day on that edge in the same year.
Metrics: Spearman rank correlation per year; and, because big roads are obviously busier, the correlation *within*
road class, which is what the model must get right beyond "highways are busy".
"""
import pathlib, re
import numpy as np, pandas as pd, shapely
from pyproj import Transformer
from scipy.stats import spearmanr
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis" / "output" / "street_validation"; OUT.mkdir(parents=True, exist_ok=True)
atr = pd.read_csv(ROOT / "data/ref/dot/atr_segment_year.csv")
atr = atr[atr.n >= 96 * 2]                                 # at least two full days of counting
atr["days"] = atr.n / 96; atr["adt_dir"] = atr.v / atr.days
seg = atr.groupby(["segmentid", "yr", "street", "wktgeom"], as_index=False).agg(adt=("adt_dir", "sum"), days=("days", "max"))
xy = seg.wktgeom.str.extract(r"POINT \(([-\d.]+) ([-\d.]+)\)").astype(float)
lon, lat = Transformer.from_crs(2263, 4326, always_xy=True).transform(xy[0].values, xy[1].values)
seg["lon"], seg["lat"] = lon, lat

e = pd.read_parquet(ROOT / "data/ref/street_edges.parquet", columns=["edge_id", "class", "car", "name", "wkb"])
e = e[e.car].reset_index(drop=True)
geom = shapely.from_wkb(e.wkb.values)
# local metric projection (metres) around NYC
k = 111320 * np.cos(np.radians(40.72))
to_m = lambda g: shapely.transform(g, lambda c: np.c_[(c[:, 0] + 73.95) * k, (c[:, 1] - 40.72) * 110540])
gm = to_m(geom); tree = shapely.STRtree(gm)
pts = shapely.points((seg.lon.values + 73.95) * k, (seg.lat.values - 40.72) * 110540)
norm = lambda s: re.sub(r"\b(STREET|ST|AVENUE|AVE|AV|ROAD|RD|BOULEVARD|BLVD|PLACE|PL|EAST|WEST|E|W|NORTH|SOUTH|THE)\b", "", str(s).upper()).replace(" ", "")
pick = []
for i, p in enumerate(pts):
    cand = tree.query(p, predicate="dwithin", distance=40)
    if len(cand) == 0:
        pick.append(-1); continue
    d = shapely.distance(gm[cand], p)
    nm = np.array([norm(x) for x in e.name.values[cand]]); want = norm(seg.street.iloc[i])
    match = np.array([bool(want) and (want in n or n in want) and len(n) > 0 for n in nm])
    order = np.lexsort((d, ~match))
    pick.append(int(cand[order[0]]) if (match.any() or d.min() < 15) else -1)
seg["edge"] = pick
seg = seg[seg.edge >= 0].copy()
seg["edge_id"] = e.edge_id.values[seg.edge]; seg["road_class"] = e["class"].values[seg.edge]

z = np.load(ROOT / "data/ref/edge_volume_car.npz"); V, names = z["volume"], [str(x) for x in z["names"]]
def model_per_day(edge_id, yr):
    cols = [i for i, n in enumerate(names) if n.endswith(f":{yr}")]
    return float(V[edge_id, cols].sum()) / 365 if cols else np.nan
seg["model"] = [model_per_day(a, b) for a, b in zip(seg.edge_id, seg.yr)]
seg = seg[seg.model.notna() & (seg.adt > 0)]
seg.to_csv(OUT / "matched_counts.csv", index=False)

rows = []
for yr, g in seg.groupby("yr"):
    if len(g) < 30: continue
    r = spearmanr(g.adt, g.model).statistic
    within = [spearmanr(c.adt, c.model).statistic for _, c in g.groupby("road_class") if len(c) >= 10]
    rows.append({"year": yr, "segments": len(g), "spearman": r, "spearman_within_class_mean": np.nanmean(within) if within else np.nan,
                 "median_tlc_share_pct": 100 * np.median(g.model / g.adt)})
allr = spearmanr(seg.adt, seg.model).statistic
within_all = pd.DataFrame([{"road_class": c, "segments": len(g), "spearman": spearmanr(g.adt, g.model).statistic}
                           for c, g in seg.groupby("road_class") if len(g) >= 20])
cls_rank = seg.road_class.map(seg.groupby("road_class").adt.median())
res = pd.DataFrame(rows).round(3); res.to_csv(OUT / "by_year.csv", index=False); within_all.round(3).to_csv(OUT / "by_class.csv", index=False)
summary = {"segments_matched": int(len(seg)), "segment_years": int(len(seg)), "unique_segments": int(seg.segmentid.nunique()),
           "spearman_all": round(float(allr), 3), "spearman_road_class_only_baseline": round(float(spearmanr(seg.adt, cls_rank).statistic), 3),
           "manhattan_spearman": round(float(spearmanr(seg[seg.lon > -74.03][seg.lat > 40.70].adt, seg[seg.lon > -74.03][seg.lat > 40.70].model).statistic), 3)}
pd.Series(summary).to_csv(OUT / "summary.csv")
print(summary); print(res.to_string()); print(within_all.round(3).to_string())
fig, ax = plt.subplots(figsize=(6, 5))
ax.scatter(seg.adt, seg.model, s=6, alpha=0.4, c="#1f77b4"); ax.set_xscale("log"); ax.set_yscale("log")
ax.set_xlabel("DOT counted vehicles per day (all traffic)"); ax.set_ylabel("modelled TLC vehicles per day")
ax.set_title(f"Street model vs DOT counts, {len(seg)} segment-years\nSpearman {allr:.2f}"); plt.tight_layout(); plt.savefig(OUT / "scatter.png", dpi=130)

# ---- does the model add information beyond road class? grouped 5-fold CV by segment
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import GroupKFold
X = pd.get_dummies(seg.road_class).astype(float); y = np.log(seg.adt)
Xm = X.assign(lm=np.log1p(seg.model.values))
r2 = {}
for nm, XX in (("road class only", X), ("road class + model", Xm)):
    pred = np.zeros(len(y))
    for tr, te in GroupKFold(5).split(XX, y, seg.segmentid):
        pred[te] = LinearRegression().fit(XX.iloc[tr], y.iloc[tr]).predict(XX.iloc[te])
    r2[nm] = 1 - ((y - pred) ** 2).sum() / ((y - y.mean()) ** 2).sum()
pd.Series(r2).round(3).to_csv(OUT / "cv_r2.csv"); print("cross-validated R^2 of log ADT:", {k: round(v, 3) for k, v in r2.items()})
