"""Pack every NYC building (Overture Maps footprints + heights) into map tiles for the 3D page.

Tiles are 0.04 x 0.04 degrees (about 3.4 x 4.4 km), keyed by building centroid. Each tile is a
binary blob wrapped in a minimal glTF-binary (.glb) container so it can be stored as an asset:
  BIN chunk = uint32 n | uint16 height_dm[n] | uint16 nverts[n] | (pad to 4) | uint16 xy[2 * sum(nverts)]
Coordinates are 1e-5 degree steps from (-74.27, 40.49): x = (lon + 74.27) * 1e5, y = (lat - 40.49) * 1e5.
Rings are outer footprints, simplified to ~0.5 m, closing point dropped.

Outputs: web/assets/bldg/<tx>_<ty>.glb and web/data/buildings_index.json
"""
import json
import pathlib
import struct

import numpy as np
import pyarrow.parquet as pq
import shapely

ROOT = pathlib.Path(__file__).resolve().parents[2]
REF = ROOT / "data/ref"
OUT = ROOT / "web/assets/bldg"
OUT.mkdir(parents=True, exist_ok=True)
X0, Y0, TILE = -74.27, 40.49, 0.04

tab = pq.read_table(REF / "overture_buildings.parquet", columns=["geometry", "height", "num_floors"])
g = shapely.from_wkb(tab.column("geometry").to_numpy(zero_copy_only=False))
h = tab.column("height").to_numpy(zero_copy_only=False).astype(float)
fl = tab.column("num_floors").to_numpy(zero_copy_only=False).astype(float)
h = np.where(np.isfinite(h), h, np.where(np.isfinite(fl), fl * 3.2, 8.0))
h = np.clip(h, 2.5, 600)

z = json.load(open(REF / "taxi_zones.geojson"))
nyc = shapely.union_all([shapely.make_valid(shapely.geometry.shape(f["geometry"])).buffer(0) for f in z["features"]])
shapely.prepare(nyc)
c = shapely.centroid(g)
cx, cy = shapely.get_x(c), shapely.get_y(c)
keep = shapely.contains_xy(nyc, cx, cy)
g, h, cx, cy = g[keep], h[keep], cx[keep], cy[keep]
g = shapely.simplify(g, 0.000005, preserve_topology=True)

# explode multipolygons, keep the outer ring
parts, idx = shapely.get_parts(g, return_index=True)
rings = shapely.get_exterior_ring(parts)
h, cx, cy = h[idx], cx[idx], cy[idx]
coords, ring_idx = shapely.get_coordinates(rings, return_index=True)
nv = np.bincount(ring_idx, minlength=len(rings)) - 1          # drop closing point
first = np.r_[0, np.cumsum(nv + 1)[:-1]]
ok = nv >= 3
print(f"{len(rings):,} footprints, {ok.sum():,} usable, {nv[ok].sum():,} vertices")

q = np.empty((len(coords), 2), dtype=np.int64)
q[:, 0] = np.round((coords[:, 0] - X0) * 1e5)
q[:, 1] = np.round((coords[:, 1] - Y0) * 1e5)
assert q.min() >= 0 and q.max() < 65536
tx = np.floor((cx - X0) / TILE).astype(int)
ty = np.floor((cy - Y0) / TILE).astype(int)


def glb(payload: bytes) -> bytes:
    js = json.dumps({"asset": {"version": "2.0", "generator": "nyc-mobility"}, "buffers": [{"byteLength": len(payload)}]}).encode()
    js += b" " * (-len(js) % 4)
    payload += b"\0" * (-len(payload) % 4)
    total = 12 + 8 + len(js) + 8 + len(payload)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(js), b"JSON") + js
            + struct.pack("<I4s", len(payload), b"BIN\0") + payload)


index = {}
for key in sorted(set(zip(tx[ok], ty[ok]))):
    sel = np.flatnonzero(ok & (tx == key[0]) & (ty == key[1]))
    n = len(sel)
    hd = np.round(h[sel] * 10).astype(np.uint16)
    nvs = nv[sel].astype(np.uint16)
    xy = np.concatenate([q[first[i]:first[i] + nv[i]] for i in sel]).astype(np.uint16)
    head = struct.pack("<I", n) + hd.tobytes() + nvs.tobytes()
    head += b"\0" * (-len(head) % 4)
    blob = glb(head + xy.tobytes())
    name = f"{key[0]}_{key[1]}"
    (OUT / f"{name}.glb").write_bytes(blob)
    index[name] = {"n": int(n), "bytes": len(blob)}
(ROOT / "web/data/buildings_index.json").write_text(json.dumps(index))
sizes = [v["bytes"] for v in index.values()]
print(len(index), "tiles,", f"{sum(sizes) / 1e6:.1f} MB total, largest {max(sizes) / 1e6:.2f} MB")
