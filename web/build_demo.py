"""Build the public demo (site/) from the page source in web/page2, for GitHub Pages.

The hosted page reads datasets and binary assets from the artifact store (/_blob/... urls). The demo serves the
same files statically: datasets from web/data, map assets from web/assets, and a small runtime (demo/dash-shim.js)
in place of the dashboard host.  Usage: python web/build_demo.py [out_dir]
"""
import gzip
import hashlib
import json
import pathlib
import re
import shutil
import sys

WEB = pathlib.Path(__file__).resolve().parent
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else WEB.parent / "site"
PAGE = WEB / "page2"

DATASETS = {   # dataset id -> file in web/data (same files the hosted page was given)
    "effects": ("weather_effects_history.json", "json"), "mode_totals": ("mode_totals.csv", "csv"),
    "monthly_trips": ("monthly_trips.csv", "csv"), "routes": ("routes.json", "json"),
    "stations_year": ("stations_year.csv", "csv"), "zone_month": ("zone_month.json", "json"),
    "zones": ("taxi_zones.geojson", "json"),
}
NAMED = {   # asset-manifest keys whose files were uploaded after the id list was written
    "ez": "flow/edge_zone.glb", "hod": "flow/hod.glb",
    **{f"rb.{b}": f"flow/routes_{b.lower().replace(' ', '_')}.glb" for b in ("Manhattan", "Brooklyn", "Queens", "Bronx", "Staten Island")},
}


def blob_to_file():
    """Map each /_blob id to its local file: ids_*.txt pairs blob ids with the sha256 prefix of the uploaded file."""
    by_sha = {hashlib.sha256(f.read_bytes()).hexdigest()[:8]: f for f in (WEB / "assets").rglob("*.glb")}
    out = {}
    for f in (WEB / "assets").glob("ids_*.txt"):
        for line in f.read_text().split("\n"):
            p = line.split()
            if len(p) >= 2 and p[1] in by_sha:
                out[p[0]] = by_sha[p[1]].relative_to(WEB / "assets").as_posix()
    return out


def manifest():
    text = (PAGE / "assets.js").read_text()
    m = json.loads(text[text.index("{"): text.rindex("}") + 1])
    ids = blob_to_file()
    for key, rel in NAMED.items():   # keys like rb.Manhattan
        node = m
        *path, last = key.split(".")
        for k in path:
            node = node[k]
        ids[node[last].rsplit("/", 1)[-1]] = rel
    missing = set()

    def fix(v):
        if isinstance(v, dict):
            return {k: fix(x) for k, x in v.items()}
        if isinstance(v, list):
            return [fix(x) for x in v]
        if isinstance(v, str) and v.startswith("/_blob/"):
            b = v.rsplit("/", 1)[-1]
            if b not in ids:
                missing.add(b)
                return v
            return "assets/" + ids[b]
        return v
    m = fix(m)
    if missing:
        raise SystemExit(f"{len(missing)} assets have no local file: {sorted(missing)[:5]}")
    return m


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    (OUT / "data").mkdir(parents=True)
    m = manifest()
    used = set(re.findall(r'"assets/([^"]+)"', json.dumps(m)))
    gz = {}
    for rel in used:   # GitHub Pages does not compress binary files, so they are shipped gzipped and unpacked in the page
        dest = OUT / "assets" / (rel + ".gz")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(gzip.compress((WEB / "assets" / rel).read_bytes(), 9, mtime=0))
        gz[rel] = rel + ".gz"
    m = json.loads(re.sub(r'"assets/([^"]+)"', lambda x: '"assets/' + gz[x[1]] + '"', json.dumps(m)))
    for name, _ in DATASETS.values():
        shutil.copy2(WEB / "data" / name, OUT / "data" / name)
    for f in ("dash-shim.js", "theme.css", "d3.min.js"):
        shutil.copy2(WEB / "demo" / f, OUT / f)
    shutil.copy2(PAGE / "map3d.js", OUT / "map3d.js")
    (OUT / "assets.js").write_text("window.NM_ASSETS = " + json.dumps(m, separators=(",", ":")) + ";\n")
    ds = {k: {"url": f"data/{n}", "format": fmt} for k, (n, fmt) in DATASETS.items()}
    ds.update(views={"local": "nm-demo-shared-views"}, myviews={"local": "nm-demo-views"})
    page = (PAGE / "index.html").read_text()
    head = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NYC mobility and weather, 2009 to 2026: 3.9 billion trips on a 3D map</title>
<meta name="description" content="Every NYC taxi, Uber, Lyft and Citi Bike trip since 2009, joined to hourly weather, on an interactive 3D street map.">
<link rel="stylesheet" href="theme.css">
<script src="d3.min.js"></script>
<script>window.NM_DATASETS = {json.dumps(ds)};</script>
<script src="dash-shim.js"></script>
</head>
<body>
<div class="nm-demo-bar">Public demo of <a href="https://github.com/esucre02/NYC-Data-Analysis-Mobility-and-Weather">NYC Data Analysis: Mobility and Weather</a>.
Saved views stay in this browser.</div>
"""
    (OUT / "index.html").write_text(head + page + "\n</body>\n</html>\n")
    (OUT / ".nojekyll").write_text("")
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print(f"site built in {OUT}: {len(used)} assets, {size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
