"""Shortest street paths between every pair of taxi zones, on the car and the bike graph.

Each zone is represented by the graph node nearest its representative point (inside the
zone). Paths minimise street length; one-way rules are not modelled, so routes are a
street-level approximation of where zone-to-zone flows travel, not GPS traces.

Outputs (data/ref):
  paths_<graph>.npz       sparse incidence matrix: row = OD pair, col = edge_id
  paths_<graph>_od.parquet row index -> (pu_zone, do_zone, path_length_m)
  zone_node_<graph>.parquet
"""
import sys

import numpy as np
import pandas as pd
from scipy import sparse
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree

from common import REF

edges = pd.read_parquet(REF / "street_edges.parquet", columns=["edge_id", "u", "v", "length_m", "car", "bike"])
nodes = pd.read_parquet(REF / "street_nodes.parquet")
zones = pd.read_parquet(REF / "dim_zone.parquet", columns=["zone_id", "centroid_lat", "centroid_lng"])
N = len(nodes)

for graph in sys.argv[1:] or ["car", "bike"]:
    e = edges[edges[graph]].copy()
    e = e.sort_values("length_m").drop_duplicates(["u", "v"])          # keep shortest parallel edge
    w = np.maximum(e.length_m.to_numpy(), 0.1)
    A = sparse.coo_matrix((np.r_[w, w], (np.r_[e.u, e.v], np.r_[e.v, e.u])), shape=(N, N)).tocsr()
    ncomp, lab = connected_components(A, directed=False)
    big = np.bincount(lab).argmax()
    keep = np.flatnonzero(lab == big)
    tree = cKDTree(nodes.loc[keep, ["lon", "lat"]].to_numpy() * [0.76, 1.0])
    _, idx = tree.query(zones[["centroid_lng", "centroid_lat"]].to_numpy() * [0.76, 1.0])
    znode = keep[idx]
    pd.DataFrame({"zone_id": zones.zone_id, "node": znode}).to_parquet(REF / f"zone_node_{graph}.parquet", index=False)

    # edge lookup by unordered node pair
    key = np.minimum(e.u.to_numpy(), e.v.to_numpy()).astype(np.int64) * N + np.maximum(e.u.to_numpy(), e.v.to_numpy())
    lookup = pd.Series(e.edge_id.to_numpy(), index=key)
    lookup = lookup[~lookup.index.duplicated()]

    rows, cols, od = [], [], []
    for oi in range(0, len(znode), 40):
        batch = znode[oi:oi + 40]
        dist, pred = dijkstra(A, directed=False, indices=batch, return_predecessors=True)
        for bi, o in enumerate(batch):
            for di, d in enumerate(znode):
                r = len(od)
                od.append((int(zones.zone_id.iloc[oi + bi]), int(zones.zone_id.iloc[di]), float(dist[bi, d])))
                if d == o or not np.isfinite(dist[bi, d]):
                    continue
                path = [d]
                p = pred[bi]
                while path[-1] != o:
                    path.append(p[path[-1]])
                path = np.array(path, dtype=np.int64)
                k = np.minimum(path[:-1], path[1:]) * N + np.maximum(path[:-1], path[1:])
                eids = lookup.reindex(k).dropna().to_numpy(dtype=np.int64)
                rows.append(np.full(len(eids), r, dtype=np.int32))
                cols.append(eids.astype(np.int32))
        print(graph, f"origins {oi + len(batch)}/{len(znode)}", flush=True)
    rows, cols = np.concatenate(rows), np.concatenate(cols)
    P = sparse.csr_matrix((np.ones(len(rows), dtype=np.float32), (rows, cols)), shape=(len(od), int(edges.edge_id.max()) + 1))
    sparse.save_npz(REF / f"paths_{graph}.npz", P)
    pd.DataFrame(od, columns=["pu_zone", "do_zone", "path_length_m"]).to_parquet(REF / f"paths_{graph}_od.parquet", index=False)
    print(graph, "paths:", P.shape, "nonzeros", P.nnz, "components", ncomp)
