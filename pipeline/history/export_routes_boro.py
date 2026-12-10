"""Busiest routes per borough, for the 3D page's borough picker.

  web/assets/flow/routes_boro.glb  JSON chunk extras = {routes: {key: polyline}, top: {borough: {mode: {YYYY-MM: [[key, from, to, trips], ...]}}}}
      the 15 busiest routes per borough, mode and month that start or end in the borough (zone-to-zone for taxi
      and app rides, station-to-station for Citi Bike under mode "citi_bike_station"), on shortest street paths.
      routes holds only paths that web/data/routes.json (the city-wide top 15) does not already have.
"""
import json
import pathlib
import struct

import duckdb
import numpy as np
import pandas as pd
import shapely
from scipy import sparse
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree

ROOT = pathlib.Path(__file__).resolve().parents[2]
REF = ROOT / "data/ref"
OUT = ROOT / "web/assets/flow"
TOP = 15
CAR_MODES = ["yellow_taxi", "green_taxi", "uber", "lyft", "other_app"]
have = set(json.loads((ROOT / "web/data/routes.json").read_text())["routes"])


def glb(payload: bytes, extras=None) -> bytes:
    meta = {"asset": {"version": "2.0", "generator": "nyc-mobility"}, "buffers": [{"byteLength": len(payload)}]}
    if extras:
        meta["extras"] = extras
    js = json.dumps(meta, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    payload += b"\0" * (-len(payload) % 4)
    total = 12 + 8 + len(js) + 8 + len(payload)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(js), b"JSON") + js
            + struct.pack("<I4s", len(payload), b"BIN\0") + payload)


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


zones = json.loads((ROOT / "web/data/taxi_zones.geojson").read_text())["features"]
boro_of = {f["properties"]["id"]: f["properties"]["borough"] for f in zones}
BOROS = ["Manhattan", "Brooklyn", "Queens", "Bronx", "Staten Island"]
con = duckdb.connect(str(ROOT / "data/history.duckdb"), read_only=True)
edges = pd.read_parquet(REF / "street_edges.parquet", columns=["edge_id", "u", "v", "length_m", "wkb", "bike"])
egeom = shapely.from_wkb(edges.wkb.values)
nodes = pd.read_parquet(REF / "street_nodes.parquet")
routes, top = {}, {}

# ---- zone-to-zone routes for taxi and app rides
od = con.execute("SELECT month, mode, pu_zone, do_zone, trips FROM mart_od_month WHERE pu_zone <> do_zone AND pu_zone BETWEEN 1 AND 263 AND do_zone BETWEEN 1 AND 263").df()
od = od[od["mode"].isin(CAR_MODES)]
od = pd.concat([od, od.groupby(["month", "pu_zone", "do_zone"], as_index=False).trips.sum().assign(mode="all_car")], ignore_index=True)
od["bp"] = od.pu_zone.map(boro_of)
od["bd"] = od.do_zone.map(boro_of)
Pr = sparse.load_npz(REF / "paths_car.npz").tocsr()
pod = pd.read_parquet(REF / "paths_car_od.parquet")
row_of = pd.Series(np.arange(len(pod)), index=pd.MultiIndex.from_arrays([pod.pu_zone, pod.do_zone]))
row_of = row_of[~row_of.index.duplicated()]
for b in BOROS:
    sub = od[(od.bp == b) | (od.bd == b)].sort_values("trips", ascending=False).groupby(["mode", "month"]).head(TOP)
    for r in sub.itertuples():
        key = f"zc{r.pu_zone}-{r.do_zone}"
        if key not in have and key not in routes:
            i = row_of.get((r.pu_zone, r.do_zone))
            if i is None:
                continue
            eids = Pr.indices[Pr.indptr[i]:Pr.indptr[i + 1]]
            if len(eids) == 0:
                continue
            routes[key] = quant(shapely.union_all(egeom[eids]))
        top.setdefault(b, {}).setdefault(r.mode, {}).setdefault(r.month.strftime("%Y-%m"), []).append([key, int(r.pu_zone), int(r.do_zone), int(r.trips)])
    print(b, "zone routes", flush=True)

# ---- station-to-station routes for Citi Bike
st = con.execute("""
    WITH s AS (SELECT station_name, median(lat) lat, median(lng) lng FROM mart_station_month GROUP BY 1)
    SELECT t.month, t.start_name, t.end_name, t.trips, a.lat alat, a.lng alng, b.lat blat, b.lng blng
    FROM mart_station_od_month t JOIN s a ON a.station_name = t.start_name JOIN s b ON b.station_name = t.end_name
    WHERE t.start_name <> t.end_name AND t.trips >= 20""").df()
zg = [shapely.geometry.shape(f["geometry"]) for f in zones]
ztree = shapely.STRtree(zg)
names = pd.concat([st[["start_name", "alng", "alat"]].set_axis(["n", "x", "y"], axis=1), st[["end_name", "blng", "blat"]].set_axis(["n", "x", "y"], axis=1)]).drop_duplicates("n")
pi, gi = ztree.query(shapely.points(names.x, names.y), predicate="within")
sb = pd.Series([None] * len(names), index=names.n.to_numpy(), dtype=object)
sb.iloc[pi] = [zones[g]["properties"]["borough"] for g in gi]
st["ba"] = st.start_name.map(sb)
st["bb"] = st.end_name.map(sb)
pick = []
for b in BOROS:
    s = st[(st.ba == b) | (st.bb == b)].sort_values("trips", ascending=False).groupby("month").head(TOP).assign(boro=b)
    pick.append(s)
st = pd.concat(pick, ignore_index=True)
be = edges[edges.bike].sort_values("length_m").drop_duplicates(["u", "v"])
N = len(nodes)
w = np.maximum(be.length_m.to_numpy(), 0.1)
A = sparse.coo_matrix((np.r_[w, w], (np.r_[be.u, be.v], np.r_[be.v, be.u])), shape=(N, N)).tocsr()
_, lab = connected_components(A, directed=False)
keep = np.flatnonzero(lab == np.bincount(lab).argmax())
tree = cKDTree(nodes.loc[keep, ["lon", "lat"]].to_numpy() * [0.76, 1.0])
key_n = np.minimum(be.u.to_numpy(), be.v.to_numpy()).astype(np.int64) * N + np.maximum(be.u.to_numpy(), be.v.to_numpy())
lookup = pd.Series(be.edge_id.to_numpy(), index=key_n)
lookup = lookup[~lookup.index.duplicated()]
st["a"] = keep[tree.query(st[["alng", "alat"]].to_numpy() * [0.76, 1.0])[1]]
st["b"] = keep[tree.query(st[["blng", "blat"]].to_numpy() * [0.76, 1.0])[1]]
pairs = st.drop_duplicates(["start_name", "end_name"])
pairs = pairs[[f"s:{a}>{b}" not in have for a, b in zip(pairs.start_name, pairs.end_name)]]
origins = pairs.a.unique()
print("bike pairs to route", len(pairs), "from", len(origins), "origins", flush=True)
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
    if key in routes or key in have:
        top.setdefault(r.boro, {}).setdefault("citi_bike_station", {}).setdefault(r.month.strftime("%Y-%m"), []).append(
            [key, r.start_name, r.end_name, int(r.trips)])
for bt in top.values():
    for mt in bt.values():
        for lst in mt.values():
            lst.sort(key=lambda r: -r[3])
(OUT / "routes_boro.glb").write_bytes(glb(b"\0\0\0\0", {"routes": routes, "top": top}))
print("routes_boro.glb", f"{(OUT / 'routes_boro.glb').stat().st_size / 1e6:.1f} MB", len(routes), "new routes")

# one smaller file per borough, loaded only when that borough is picked
for b, bt in top.items():
    need = {r[0] for mt in bt.values() for lst in mt.values() for r in lst}
    sub = {k: routes[k] for k in need if k in routes}
    f = OUT / f"routes_{b.lower().replace(' ', '_')}.glb"
    f.write_bytes(glb(b"\0\0\0\0", {"routes": sub, "top": bt}))
    print(f.name, f"{f.stat().st_size / 1e6:.2f} MB")
(OUT / "routes_boro.glb").unlink()
