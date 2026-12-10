"""Extract every NYC building footprint (with height where known) from Overture Maps over plain HTTPS.

Reads only the row groups whose bbox statistics overlap NYC. Output:
  data/ref/overture_buildings.parquet  (id, geometry WKB, height, num_floors, class)
"""
import os
import sys
import xml.etree.ElementTree as ET
import urllib.request
import ssl
from concurrent.futures import ThreadPoolExecutor

import fsspec
import pyarrow as pa
import pyarrow.parquet as pq

from common import REF

RELEASE = sys.argv[1] if len(sys.argv) > 1 else "2026-11-18.0"
BASE = "https://overturemaps-us-west-2.s3.amazonaws.com"
PREFIX = f"release/{RELEASE}/theme=buildings/type=building/"
XMIN, XMAX, YMIN, YMAX = -74.27, -73.69, 40.49, 40.92
COLS = ["id", "subtype", "class", "geometry", "bbox", "height", "num_floors", "min_height", "roof_height"]

ctx = ssl.create_default_context(cafile=os.path.expanduser("~/.ccr/ca-bundle.crt"))
ns = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
x = ET.fromstring(urllib.request.urlopen(f"{BASE}/?list-type=2&prefix={PREFIX}", context=ctx).read())
keys = [c.find("s:Key", ns).text for c in x.findall("s:Contents", ns)]
fs = fsspec.filesystem("https", client_kwargs={"trust_env": True})


def stat(rg, path):
    names = [rg.column(i).path_in_schema for i in range(rg.num_columns)]
    s = rg.column(names.index(path)).statistics
    return (s.min, s.max) if s is not None and s.has_min_max else (None, None)


def scan(key):
    f = pq.ParquetFile(fs.open(f"{BASE}/{key}", block_size=1 << 20))
    md = f.metadata
    groups = []
    for i in range(md.num_row_groups):
        rg = md.row_group(i)
        xmin, _ = stat(rg, "bbox.xmin")
        _, xmax = stat(rg, "bbox.xmax")
        ymin, _ = stat(rg, "bbox.ymin")
        _, ymax = stat(rg, "bbox.ymax")
        if None in (xmin, xmax, ymin, ymax):
            continue
        if xmax >= XMIN and xmin <= XMAX and ymax >= YMIN and ymin <= YMAX:
            groups.append(i)
    if not groups:
        return None
    avail = [c for c in COLS if c in f.schema_arrow.names]
    t = f.read_row_groups(groups, columns=avail)
    b = t.column("bbox")
    import pyarrow.compute as pc
    mask = pc.and_(pc.and_(pc.greater_equal(pc.struct_field(b, "xmax"), XMIN), pc.less_equal(pc.struct_field(b, "xmin"), XMAX)),
                   pc.and_(pc.greater_equal(pc.struct_field(b, "ymax"), YMIN), pc.less_equal(pc.struct_field(b, "ymin"), YMAX)))
    t = t.filter(mask)
    t = t.drop_columns([c for c in ["bbox"] if c in t.column_names])
    print(key.rsplit("/", 1)[-1][:12], len(groups), "row groups ->", t.num_rows, "buildings", flush=True)
    return t if t.num_rows else None


with ThreadPoolExecutor(8) as ex:
    parts = [t for t in ex.map(scan, keys) if t is not None]
tab = pa.concat_tables(parts, promote_options="default")
pq.write_table(tab, REF / "overture_buildings.parquet", compression="zstd")
print("total", tab.num_rows)
