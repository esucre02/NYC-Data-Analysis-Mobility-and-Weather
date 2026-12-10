"""Extra binary assets for the 3D page.

  web/assets/flow/edge_zone.glb  uint16 per street edge: the taxi zone its midpoint lies in (0 = outside NYC or on water)
  web/assets/flow/hod.glb        uint8 [mode 6][year 2009..2026][zone 0..263][hour 24]: share of the zone's daily
                                 trips in that hour x 24 (1.0 = an average hour), stored x 64; zone 0 = whole city
"""
import json
import pathlib
import struct

import duckdb
import numpy as np
import pandas as pd
import shapely



def glb(payload: bytes, extras=None) -> bytes:
    """Wrap bytes in a minimal .glb (the page's asset store takes .glb, not raw binaries)."""
    meta = {"asset": {"version": "2.0", "generator": "nyc-mobility"}, "buffers": [{"byteLength": len(payload)}]}
    if extras:
        meta["extras"] = extras
    js = json.dumps(meta, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    payload += b"\0" * (-len(payload) % 4)
    total = 12 + 8 + len(js) + 8 + len(payload)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(js), b"JSON") + js
            + struct.pack("<I4s", len(payload), b"BIN\0") + payload)


ROOT = pathlib.Path(__file__).resolve().parents[2]
REF = ROOT / "data/ref"
OUT = ROOT / "web/assets/flow"
MODES = ["yellow_taxi", "green_taxi", "uber", "lyft", "other_app", "citi_bike"]
YEARS = list(range(2009, 2027))

# ---- street edge -> zone
zones = json.loads((ROOT / "web/data/taxi_zones.geojson").read_text())["features"]
zid = np.array([f["properties"]["id"] for f in zones])
zgeom = np.array([shapely.geometry.shape(f["geometry"]) for f in zones])
tree = shapely.STRtree(zgeom)
edges = pd.read_parquet(REF / "street_edges.parquet", columns=["edge_id", "wkb"]).sort_values("edge_id")
mid = shapely.line_interpolate_point(shapely.from_wkb(edges.wkb.values), 0.5, normalized=True)
ez = np.zeros(len(edges), dtype=np.uint16)
pi, gi = tree.query(mid, predicate="within")
ez[pi] = zid[gi]
(OUT / "edge_zone.glb").write_bytes(glb(ez.tobytes()))
print("edge_zone.glb", len(ez), "edges,", int((ez == 0).sum()), "outside every zone")

# ---- hour-of-day profile per mode, year and zone
con = duckdb.connect(str(ROOT / "data/history.duckdb"), read_only=True)
h = con.execute("SELECT year, mode, zone_id, hod, sum(trips) t FROM mart_zone_hod_year WHERE zone_id BETWEEN 1 AND 263 GROUP BY ALL").df()
arr = np.zeros((len(MODES), len(YEARS), 264, 24), dtype=np.uint8)
for (m, y), g in h.groupby(["mode", "year"]):
    if m not in MODES or y not in YEARS:
        continue
    piv = g.pivot_table(index="zone_id", columns="hod", values="t", aggfunc="sum").reindex(columns=range(24), fill_value=0).fillna(0)
    tot = piv.sum(axis=1)
    city = piv.sum(axis=0)
    rows = {0: city.to_numpy()}
    for z, r in piv.iterrows():
        if tot[z] >= 200:          # thin zones fall back to the city profile
            rows[int(z)] = r.to_numpy()
    for z, r in rows.items():
        s = r / max(r.sum(), 1) * 24
        arr[MODES.index(m), YEARS.index(y), z] = np.clip(np.round(s * 64), 0, 255).astype(np.uint8)
(OUT / "hod.glb").write_bytes(glb(arr.tobytes(), {"modes": MODES, "years": YEARS, "scale": 64}))
print("hod.glb", arr.nbytes)
