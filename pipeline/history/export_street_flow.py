"""Export the full street network and modelled traffic on every street for the 3D page.

  web/assets/flow/streets.glb       every street segment, indexed by edge_id
      BIN = uint32 E | uint8 tier[E] | pad | uint16 name[E] | uint16 nverts[E] | pad | uint16 xy[...]
      street names are in the JSON chunk under extras.names (name[e] indexes it, 0 = unnamed)
      (same 1e-5 degree grid as the building tiles; tier 1 motorway .. 6 service/other)
  web/assets/flow/<mode>_<year>.glb one byte per edge: round(255 * log1p(v) / log1p(vmax)), 0 = no traffic
  web/data/flow_index.json          {mode: {year: vmax}}  (vmax = modelled yearly trips on the busiest segment)
"""
import json
import pathlib
import struct

import numpy as np
import pandas as pd
import shapely

ROOT = pathlib.Path(__file__).resolve().parents[2]
REF = ROOT / "data/ref"
OUT = ROOT / "web/assets/flow"
OUT.mkdir(parents=True, exist_ok=True)
X0, Y0 = -74.27, 40.49
TIERS = {"motorway": 1, "trunk": 1, "primary": 2, "secondary": 2, "tertiary": 3,
         "residential": 4, "unclassified": 4, "living_street": 4, "cycleway": 5}
CAR_MODES = ["yellow_taxi", "green_taxi", "uber", "lyft", "other_app"]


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


def pad(b):
    return b + b"\0" * (-len(b) % 4)


edges = pd.read_parquet(REF / "street_edges.parquet", columns=["edge_id", "class", "name", "wkb"]).sort_values("edge_id")
assert (edges.edge_id.to_numpy() == np.arange(len(edges))).all()
E = len(edges)
g = shapely.simplify(shapely.from_wkb(edges.wkb.values), 0.00001)
coords, idx = shapely.get_coordinates(g, return_index=True)
nv = np.bincount(idx, minlength=E).astype(np.uint16)
xy = np.empty((len(coords), 2), dtype=np.uint16)
xy[:, 0] = np.clip(np.round((coords[:, 0] - X0) * 1e5), 0, 65535)
xy[:, 1] = np.clip(np.round((coords[:, 1] - Y0) * 1e5), 0, 65535)
tier = edges["class"].map(TIERS).fillna(6).to_numpy(dtype=np.uint8)
nm = edges["name"].fillna("").astype(str).to_numpy()
names = [""] + sorted(set(nm) - {""})
assert len(names) < 65536
nid = pd.Series(np.arange(len(names)), index=names).reindex(nm).to_numpy(dtype=np.uint16)
(OUT / "streets.glb").write_bytes(glb(pad(struct.pack("<I", E) + tier.tobytes()) + pad(nid.tobytes() + nv.tobytes()) + xy.tobytes(),
                                      {"names": names}))
print("streets.glb", f"{(OUT / 'streets.glb').stat().st_size / 1e6:.1f} MB", E, "edges", len(coords), "points")

index = {}
car = np.load(REF / "edge_volume_car.npz")
bike = np.load(REF / "edge_volume_bike.npz")
cols = {}
for z in (car, bike):
    for j, name in enumerate(z["names"]):
        m, y = str(name).split(":")
        cols[(m, y)] = z["volume"][:, j].astype(np.float64)
for y in sorted({y for m, y in cols if m in CAR_MODES}):
    cols[("all_car", y)] = sum(cols[(m, y)] for m in CAR_MODES if (m, y) in cols)
for (m, y), v in sorted(cols.items()):
    vmax = float(v.max())
    if vmax <= 0:
        continue
    q = np.round(255 * np.log1p(v) / np.log1p(vmax)).astype(np.uint8)
    q[(v > 0) & (q == 0)] = 1
    (OUT / f"{m}_{y}.glb").write_bytes(glb(q.tobytes()))
    index.setdefault(m, {})[y] = round(vmax)
(ROOT / "web/data/flow_index.json").write_text(json.dumps(index))
print(sum(len(v) for v in index.values()), "mode-year volume files;",
      {m: f"{(np.array([cols[(m, y)] for y in index[m]]).sum(0) > 0).mean():.1%} of edges carry traffic" for m in index})
