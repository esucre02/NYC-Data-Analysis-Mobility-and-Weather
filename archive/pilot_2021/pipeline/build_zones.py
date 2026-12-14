"""Convert the TLC taxi-zone polygons (sp object in an .rda file) to GeoJSON + a
zone dimension parquet, and assign every Citi Bike station to a taxi zone.

Outputs:
  data/ref/taxi_zones.geojson         simplified polygons, WGS84 (for the map)
  data/ref/dim_zone.parquet           LocationID, zone, borough, centroid
"""
import json
import pathlib
import warnings

import pandas as pd
import rdata
from shapely.geometry import MultiPolygon, Polygon, mapping
from shapely.ops import unary_union

warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "ref"
OUT.mkdir(parents=True, exist_ok=True)


def load_zones():
    parsed = rdata.parser.parse_file(ROOT / "data/raw/ref/taxi_zones.rda")
    sp = rdata.conversion.convert(parsed, default_encoding="utf8")["taxi_zones"]
    attrs = sp.data.reset_index(drop=True)
    rows = []
    for i, polys in enumerate(sp.polygons):
        shells, holes = [], []
        for ring in polys.Polygons:
            (holes if bool(ring.hole[0]) else shells).append(Polygon(ring.coords))
        geom = unary_union(shells)
        if holes:
            geom = geom.difference(unary_union(holes))
        rows.append(geom)
    attrs["geometry"] = rows
    return attrs


def main():
    z = load_zones()
    lookup = pd.read_csv(ROOT / "data/raw/ref/taxi_zone_lookup.csv")
    z = z[["LocationID"]].assign(geometry=z["geometry"]).merge(lookup, on="LocationID", how="left")
    feats = []
    for r in z.itertuples():
        g = r.geometry.simplify(0.0002, preserve_topology=True)
        if not isinstance(g, (Polygon, MultiPolygon)):
            continue
        gj = mapping(g)
        # round coordinates to ~10 m to keep the file small
        gj = json.loads(json.dumps(gj), parse_float=lambda x: round(float(x), 5))
        feats.append({"type": "Feature", "properties": {"id": int(r.LocationID), "zone": r.Zone, "borough": r.Borough}, "geometry": gj})
    (OUT / "taxi_zones.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    dim = pd.DataFrame({
        "zone_id": z.LocationID.astype(int),
        "zone": z.Zone,
        "borough": z.Borough,
        "service_zone": z.service_zone,
        "centroid_lat": [g.representative_point().y for g in z.geometry],
        "centroid_lng": [g.representative_point().x for g in z.geometry],
        "wkt": [g.wkt for g in z.geometry],
    })
    dim.to_parquet(OUT / "dim_zone.parquet", index=False)
    print(f"{len(feats)} zones -> taxi_zones.geojson ({(OUT/'taxi_zones.geojson').stat().st_size/1e6:.2f} MB)")


if __name__ == "__main__":
    main()
