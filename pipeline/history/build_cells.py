"""Lookup grid: every 0.001-degree cell in the NYC bounding box -> TLC taxi zone.

Used for sources that carry coordinates instead of zone ids (yellow taxi 2009-2010,
Citi Bike all years). A cell takes the zone that contains its centre point.
"""
import numpy as np
import pandas as pd
from shapely import wkt
from shapely import points, STRtree

from common import CELL, REF

zones = pd.read_parquet(REF / "dim_zone.parquet")
geoms = [wkt.loads(w) for w in zones.wkt]
tree = STRtree(geoms)
lat = np.arange(round(40.49 * CELL), round(40.93 * CELL) + 1)
lng = np.arange(round(-74.27 * CELL), round(-73.68 * CELL) + 1)
LA, LO = np.meshgrid(lat, lng, indexing="ij")
pts = points(LO.ravel() / CELL, LA.ravel() / CELL)
pi, gi = tree.query(pts, predicate="within")
df = pd.DataFrame({"cell_lat": LA.ravel()[pi].astype("int32"), "cell_lng": LO.ravel()[pi].astype("int32"),
                   "zone_id": zones.zone_id.to_numpy()[gi].astype("int16")})
df = df.drop_duplicates(["cell_lat", "cell_lng"])
df.to_parquet(REF / "cell_zone.parquet", index=False)
print(f"{len(df):,} cells mapped to {df.zone_id.nunique()} zones")
