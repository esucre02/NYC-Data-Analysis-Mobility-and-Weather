"""Load zone-to-zone flows onto the street network and pick the busiest routes.

Outputs (web/data):
  street_volume.json  {edges: {id: quantised polyline}, volume: {mode: {year: [[edge_id, trips], ...]}}}
                      modelled yearly trips per street segment (top segments per mode-year)
  routes.json         {routes: {key: polyline}, top: {mode: {YYYY-MM: [[key, pu, do, trips], ...]}}}
                      busiest zone-to-zone (and station-to-station for Citi Bike) routes per month
"""
import json
import pathlib

import duckdb
import numpy as np
import pandas as pd
import shapely
from scipy import sparse
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

ROOT = pathlib.Path(__file__).resolve().parents[2]
REF = ROOT / "data/ref"
WEB = ROOT / "web/data"
TOP_EDGES = 2500          # street segments kept per mode-year
TOP_ROUTES = 15           # routes kept per mode-month
CAR_MODES = ["yellow_taxi", "green_taxi", "uber", "lyft", "other_app"]

con = duckdb.connect(str(ROOT / "data/history.duckdb"), read_only=True)
edges = pd.read_parquet(REF / "street_edges.parquet", columns=["edge_id", "u", "v", "length_m", "wkb", "car", "bike"])
egeom = shapely.from_wkb(edges.wkb.values)
nodes = pd.read_parquet(REF / "street_nodes.parquet")


def quant(g, tol=0.00005):
    g = shapely.simplify(g, tol)
    parts = shapely.get_parts(shapely.line_merge(g)) if g.geom_type.startswith("Multi") else [g]
    out = []
    for p in parts:
        q = np.round(shapely.get_coordinates(p) * 1e5).astype(np.int64)
        if len(q) < 2:
            continue
        flat = [int(q[0, 0]), int(q[0, 1])]
        for dx, dy in np.diff(q, axis=0):
            flat += [int(dx), int(dy)]
        out.append(flat)
    return out


od_month = con.execute("SELECT month, mode, pu_zone, do_zone, trips FROM mart_od_month").df()
od_month["year"] = od_month.month.dt.year

# ---------------------------------------------------------------- street volumes per mode-year
volume, keep_edges = {}, set()
for graph, modes in (("car", CAR_MODES), ("bike", ["citi_bike"])):
    P = sparse.load_npz(REF / f"paths_{graph}.npz").tocsc().T.tocsr()   # edges x OD rows
    od = pd.read_parquet(REF / f"paths_{graph}_od.parquet")
    row_of = pd.Series(np.arange(len(od)), index=pd.MultiIndex.from_arrays([od.pu_zone, od.do_zone]))
    row_of = row_of[~row_of.index.duplicated()]  # zones 56 and 103 have two polygons each
    sub = od_month[od_month["mode"].isin(modes)]
    groups = list(sub.groupby(["mode", "year"]))
    if graph == "car":  # all car-based modes combined
        groups += [(("all_car", y), g) for y, g in sub.groupby("year")]
    for (mode, year), g in groups:
        g = g.groupby(["pu_zone", "do_zone"], as_index=False).trips.sum()
        idx = row_of.reindex(pd.MultiIndex.from_arrays([g.pu_zone, g.do_zone]))
        ok = idx.notna().to_numpy()
        f = np.zeros(len(od), dtype=np.float64)
        np.add.at(f, idx[ok].to_numpy(dtype=np.int64), g.trips.to_numpy()[ok])
        v = P @ f
        top = np.argsort(v)[::-1][:TOP_EDGES]
        top = top[v[top] > 0]
        volume.setdefault(mode, {})[str(year)] = [[int(e), int(v[e])] for e in top]
        keep_edges.update(int(e) for e in top)
    print(graph, "volumes done", flush=True)

(WEB / "street_volume.json").write_text(json.dumps({
    "scale": 1e5,
    "note": "Modelled: zone-to-zone trips assigned to the shortest street path between zone centres.",
    "edges": {str(e): quant(egeom[e], 0.00002) for e in sorted(keep_edges)},
    "volume": volume}, separators=(",", ":")))
print("street_volume.json", f"{(WEB / 'street_volume.json').stat().st_size / 1e6:.1f} MB", len(keep_edges), "edges")

# ---------------------------------------------------------------- top zone routes per mode-month
routes, top = {}, {}
for graph, modes in (("car", CAR_MODES), ("bike", ["citi_bike"])):
    Pr = sparse.load_npz(REF / f"paths_{graph}.npz").tocsr()
    od = pd.read_parquet(REF / f"paths_{graph}_od.parquet")
    row_of = pd.Series(np.arange(len(od)), index=pd.MultiIndex.from_arrays([od.pu_zone, od.do_zone]))
    row_of = row_of[~row_of.index.duplicated()]  # zones 56 and 103 have two polygons each
    sub = od_month[od_month["mode"].isin(modes) & (od_month.pu_zone != od_month.do_zone)
                   & od_month.pu_zone.between(1, 263) & od_month.do_zone.between(1, 263)]
    if graph == "car":  # also rank all taxi + app rides together
        comb = sub.groupby(["month", "pu_zone", "do_zone"], as_index=False).trips.sum().assign(mode="all_car")
        sub = pd.concat([sub, comb], ignore_index=True)
    sub = sub.sort_values("trips", ascending=False).groupby(["mode", "month"]).head(TOP_ROUTES)
    for r in sub.itertuples():
        key = f"z{graph[0]}{r.pu_zone}-{r.do_zone}"
        if key not in routes:
            i = row_of.get((r.pu_zone, r.do_zone))
            if i is None:
                continue
            eids = Pr.indices[Pr.indptr[i]:Pr.indptr[i + 1]]
            if len(eids) == 0:
                continue
            routes[key] = quant(shapely.union_all(egeom[eids]))
        top.setdefault(r.mode, {}).setdefault(r.month.strftime("%Y-%m"), []).append([key, int(r.pu_zone), int(r.do_zone), int(r.trips)])

# ---------------------------------------------------------------- top Citi Bike station-to-station routes per month
st = con.execute("""
    WITH s AS (SELECT station_name, median(lat) lat, median(lng) lng FROM mart_station_month GROUP BY 1),
    t AS (SELECT month, start_name, end_name, trips,
                 row_number() OVER (PARTITION BY month ORDER BY trips DESC) rn
          FROM mart_station_od_month WHERE start_name <> end_name)
    SELECT t.month, t.start_name, t.end_name, t.trips, a.lat alat, a.lng alng, b.lat blat, b.lng blng
    FROM t JOIN s a ON a.station_name = t.start_name JOIN s b ON b.station_name = t.end_name
    WHERE rn <= ?""", [TOP_ROUTES]).df()
be = edges[edges.bike].sort_values("length_m").drop_duplicates(["u", "v"])
N = len(nodes)
w = np.maximum(be.length_m.to_numpy(), 0.1)
A = sparse.coo_matrix((np.r_[w, w], (np.r_[be.u, be.v], np.r_[be.v, be.u])), shape=(N, N)).tocsr()
from scipy.sparse.csgraph import connected_components  # noqa: E402
_, lab = connected_components(A, directed=False)
keep = np.flatnonzero(lab == np.bincount(lab).argmax())
tree = cKDTree(nodes.loc[keep, ["lon", "lat"]].to_numpy() * [0.76, 1.0])
key_n = np.minimum(be.u.to_numpy(), be.v.to_numpy()).astype(np.int64) * N + np.maximum(be.u.to_numpy(), be.v.to_numpy())
lookup = pd.Series(be.edge_id.to_numpy(), index=key_n)
lookup = lookup[~lookup.index.duplicated()]
st["a"] = keep[tree.query(st[["alng", "alat"]].to_numpy() * [0.76, 1.0])[1]]
st["b"] = keep[tree.query(st[["blng", "blat"]].to_numpy() * [0.76, 1.0])[1]]
pairs = st.drop_duplicates(["start_name", "end_name"])
origins = pairs.a.unique()
for oi in range(0, len(origins), 40):
    batch = origins[oi:oi + 40]
    _, pred = dijkstra(A, directed=False, indices=batch, return_predecessors=True)
    pos = {o: i for i, o in enumerate(batch)}
    for r in pairs[pairs.a.isin(batch)].itertuples():
        key = f"s:{r.start_name}>{r.end_name}"
        path, p = [r.b], pred[pos[r.a]]
        while path[-1] != r.a and path[-1] >= 0:
            path.append(p[path[-1]])
        if path[-1] != r.a:
            continue
        path = np.array(path, dtype=np.int64)
        k = np.minimum(path[:-1], path[1:]) * N + np.maximum(path[:-1], path[1:])
        eids = lookup.reindex(k).dropna().to_numpy(dtype=np.int64)
        if len(eids):
            routes[key] = quant(shapely.union_all(egeom[eids]))
for r in st.itertuples():
    key = f"s:{r.start_name}>{r.end_name}"
    if key in routes:
        top.setdefault("citi_bike_station", {}).setdefault(r.month.strftime("%Y-%m"), []).append(
            [key, r.start_name, r.end_name, int(r.trips)])

for mode_top in top.values():
    for lst in mode_top.values():
        lst.sort(key=lambda r: -r[3])
(WEB / "routes.json").write_text(json.dumps({"scale": 1e5, "routes": routes, "top": top}, separators=(",", ":")))
print("routes.json", f"{(WEB / 'routes.json').stat().st_size / 1e6:.1f} MB", len(routes), "routes")
