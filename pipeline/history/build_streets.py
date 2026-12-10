"""Build street network graphs (car, bike) and a display layer from Overture road segments.

Overture segments carry `connectors` (node ids with a fractional position along the line),
so each segment is split at its connectors into graph edges.

Outputs (data/ref):
  street_edges.parquet   edge_id, u, v, length_m, class, car, bike, name, wkb
  street_nodes.parquet   node index, connector id, lon, lat
  web/data/streets.json  quantised display polylines by class tier
"""
import json
import math

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import shapely
from shapely.ops import substring

from common import REF, ROOT

CAR = {"motorway", "trunk", "primary", "secondary", "tertiary", "residential", "unclassified", "living_street"}
BIKE = {"primary", "secondary", "tertiary", "residential", "unclassified", "living_street", "cycleway", "path", "pedestrian"}
TIERS = {"motorway": 1, "trunk": 1, "primary": 2, "secondary": 2, "tertiary": 3,
         "residential": 4, "unclassified": 4, "living_street": 4, "cycleway": 5}

t = pq.read_table(REF / "overture_segments.parquet", columns=["id", "class", "names", "geometry", "connectors"]).to_pandas()
t = t[t["class"].isin(CAR | BIKE)].reset_index(drop=True)
geoms = shapely.from_wkb(t.geometry.values)
lat0 = math.radians(40.7)
KX, KY = 111320 * math.cos(lat0), 110540  # metres per degree


def length_m(g):
    c = shapely.get_coordinates(g)
    d = np.diff(c, axis=0)
    return float(np.sqrt((d[:, 0] * KX) ** 2 + (d[:, 1] * KY) ** 2).sum())


node_ids, node_xy = {}, []


def node(cid, xy):
    if cid not in node_ids:
        node_ids[cid] = len(node_xy)
        node_xy.append(xy)
    return node_ids[cid]


rows = []
for i, (cls, names, conns) in enumerate(zip(t["class"], t["names"], t["connectors"])):
    g = geoms[i]
    if g is None or g.is_empty or conns is None or len(conns) < 2:
        continue
    name = names.get("primary") if isinstance(names, dict) else None
    conns = sorted(conns, key=lambda c: c["at"])
    for a, b in zip(conns[:-1], conns[1:]):
        if b["at"] <= a["at"]:
            continue
        seg = substring(g, a["at"], b["at"], normalized=True)
        cs = shapely.get_coordinates(seg)
        if len(cs) < 2:
            continue
        u = node(a["connector_id"], tuple(cs[0]))
        v = node(b["connector_id"], tuple(cs[-1]))
        rows.append((u, v, length_m(seg), cls, cls in CAR, cls in BIKE, name, shapely.to_wkb(seg)))

edges = pd.DataFrame(rows, columns=["u", "v", "length_m", "class", "car", "bike", "name", "wkb"])
edges.insert(0, "edge_id", np.arange(len(edges), dtype=np.int32))
edges.to_parquet(REF / "street_edges.parquet", index=False)
nxy = np.array(node_xy)
pd.DataFrame({"node": np.arange(len(nxy)), "lon": nxy[:, 0], "lat": nxy[:, 1]}).to_parquet(REF / "street_nodes.parquet", index=False)
print(f"{len(edges):,} edges, {len(nxy):,} nodes; car edges {edges.car.sum():,}, bike edges {edges.bike.sum():,}")

# ---- display layer: one simplified polyline per Overture segment, coords quantised to 1e-5 deg (~1 m)
out = {}
for i, cls in enumerate(t["class"]):
    tier = TIERS.get(cls)
    if tier is None or geoms[i] is None:
        continue
    g = shapely.simplify(geoms[i], 0.00002)
    q = np.round(shapely.get_coordinates(g) * 1e5).astype(np.int64)
    if len(q) < 2:
        continue
    flat = [int(q[0, 0]), int(q[0, 1])]
    for dx, dy in np.diff(q, axis=0):
        flat += [int(dx), int(dy)]
    out.setdefault(str(tier), []).append(flat)
web = ROOT / "web" / "data"
web.mkdir(parents=True, exist_ok=True)
(web / "streets.json").write_text(json.dumps({"scale": 1e5, "encoding": "first point absolute, then deltas",
                                               "tiers": {"1": "motorway/trunk", "2": "primary/secondary", "3": "tertiary",
                                                         "4": "residential", "5": "cycleway"},
                                               "lines": out}, separators=(",", ":")))
print({k: len(v) for k, v in out.items()}, f"{(web / 'streets.json').stat().st_size / 1e6:.1f} MB")
