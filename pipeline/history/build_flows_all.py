"""Assign every zone-to-zone trip to the whole street network, so every street gets modelled traffic.

Each trip from zone a to zone b is split in two halves, which travel opposite ways on the
(undirected) street graph:
  * half leaves one of K sample street nodes in zone a and ends at any street node in zone b,
  * half leaves one of K sample nodes in zone b and ends at any street node in zone a.
Ending at every node of the destination zone is what puts local streets on the map, not only
the arterials between zone centres. For each source node we build the shortest-path tree with
Dijkstra and push the demand up the tree (subtree sums), which gives the flow on every edge of
that tree in O(nodes). Summing over sources gives yearly modelled trips per street segment.

Outputs:
  data/ref/edge_volume_<graph>.npz   volume[edge_id, column] (float32) + column names
"""
import pathlib
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import duckdb
import numba
import numpy as np
import pandas as pd
from scipy import sparse
from scipy.sparse.csgraph import connected_components, dijkstra

ROOT = pathlib.Path(__file__).resolve().parents[2]
REF = ROOT / "data/ref"
K = int(sys.argv[2]) if len(sys.argv) > 2 else 4          # sample source nodes per zone
CAR_MODES = ["yellow_taxi", "green_taxi", "uber", "lyft", "other_app"]


@numba.njit(cache=True)
def push_up(order, pred, acc):
    # order: nodes by distance, farthest first. acc: (N, C) demand ending at each node.
    for i in range(order.shape[0]):
        t = order[i]
        p = pred[t]
        if p >= 0:
            for c in range(acc.shape[1]):
                acc[p, c] += acc[t, c]


def setup(graph):
    edges = pd.read_parquet(REF / "street_edges.parquet", columns=["edge_id", "u", "v", "length_m", graph])
    nodes = pd.read_parquet(REF / "street_nodes.parquet")
    N = len(nodes)
    e = edges[edges[graph]].sort_values("length_m").drop_duplicates(["u", "v"])
    w = np.maximum(e.length_m.to_numpy(), 0.1)
    A = sparse.coo_matrix((np.r_[w, w], (np.r_[e.u, e.v], np.r_[e.v, e.u])), shape=(N, N)).tocsr()
    A.sum_duplicates()
    _, lab = connected_components(A, directed=False)
    main = lab == np.bincount(lab).argmax()
    # node -> zone through the 0.001-degree cell grid
    cz = pd.read_parquet(REF / "cell_zone.parquet")
    key = cz.cell_lat.astype(np.int64) * 1_000_000 + (cz.cell_lng.astype(np.int64) + 500_000)
    lut = pd.Series(cz.zone_id.to_numpy(), index=key)
    lut = lut[~lut.index.duplicated()]
    nk = np.floor(nodes.lat.to_numpy() * 1000).astype(np.int64) * 1_000_000 + (np.floor(nodes.lon.to_numpy() * 1000).astype(np.int64) + 500_000)
    zone = lut.reindex(nk).fillna(0).to_numpy(dtype=np.int64)
    zone[~main] = 0
    # edge lookup for tree edges (min node, max node) -> edge id (shortest parallel edge)
    k = np.minimum(e.u.to_numpy(), e.v.to_numpy()).astype(np.int64) * N + np.maximum(e.u.to_numpy(), e.v.to_numpy())
    lookup = pd.Series(e.edge_id.to_numpy(), index=k)
    lookup = lookup[~lookup.index.duplicated()]
    return A, zone, lookup, N, len(edges)


def demand(graph):
    con = duckdb.connect(str(ROOT / "data/history.duckdb"), read_only=True)
    modes = CAR_MODES if graph == "car" else ["citi_bike"]
    od = con.execute(f"""SELECT mode, year(month) y, pu_zone a, do_zone b, sum(trips) t FROM mart_od_month
                         WHERE mode IN ({','.join('?' * len(modes))}) AND pu_zone BETWEEN 1 AND 263 AND do_zone BETWEEN 1 AND 263
                         GROUP BY ALL""", modes).df()
    cols = sorted({(m, int(y)) for m, y in zip(od["mode"], od.y)})
    ci = {c: i for i, c in enumerate(cols)}
    T = np.zeros((264, 264, len(cols)), dtype=np.float64)
    np.add.at(T, (od.a.to_numpy(), od.b.to_numpy(), [ci[(m, int(y))] for m, y in zip(od["mode"], od.y)]), od.t.to_numpy())
    return [f"{m}:{y}" for m, y in cols], T


G = {}


def init(graph):
    A, zone, lookup, N, E = setup(graph)
    names, T = demand(graph)
    S = (T + T.transpose(1, 0, 2)) / 2           # half of each trip each way
    nz = np.bincount(zone, minlength=264).astype(np.float64)
    G.update(A=A, zone=zone, lookup=lookup, N=N, E=E, S=S, nz=nz, C=len(names))


def run_source(args):
    a, src, kz = args
    A, zone, N, S, nz, C = G["A"], G["zone"], G["N"], G["S"], G["nz"], G["C"]
    dist, pred = dijkstra(A, directed=False, indices=src, return_predecessors=True)
    # demand ending at each node: S[a, zone(t)] / K_a / n_zone(t)
    per_zone = np.zeros((264, C))
    per_zone[1:] = S[a, 1:] / kz / np.maximum(nz[1:, None], 1)
    acc = per_zone[zone]
    acc[zone == 0] = 0
    acc[~np.isfinite(dist)] = 0
    reach = np.flatnonzero(np.isfinite(dist))
    order = reach[np.argsort(dist[reach])[::-1]].astype(np.int64)
    push_up(order, pred.astype(np.int64), acc)
    t = reach[pred[reach] >= 0]
    p = pred[t]
    k = np.minimum(t, p).astype(np.int64) * N + np.maximum(t, p)
    eid = G["lookup"].reindex(k).to_numpy()
    ok = ~np.isnan(eid)
    return eid[ok].astype(np.int64), acc[t[ok]].astype(np.float32)


def run_batch(batch):
    vol = np.zeros((G["E"], G["C"]), dtype=np.float64)
    for job in batch:
        eid, f = run_source(job)
        vol[eid] += f          # edge ids are unique within one source tree
    return vol


def main(graph):
    t0 = time.time()
    init(graph)
    zone = G["zone"]
    rng = np.random.default_rng(7)
    jobs = []
    for a in range(1, 264):
        cand = np.flatnonzero(zone == a)
        if len(cand) == 0 or not G["S"][a].any():
            continue
        pick = rng.choice(cand, size=min(K, len(cand)), replace=False)
        jobs += [(a, int(s), len(pick)) for s in pick]
    print(graph, len(jobs), "sources,", G["C"], "mode-years", flush=True)
    vol = np.zeros((G["E"], G["C"]), dtype=np.float64)
    batches = [jobs[i::16] for i in range(16)]     # each worker sums its own batch, so results stay small
    with ProcessPoolExecutor(4, initializer=init, initargs=(graph,)) as ex:
        for i, v in enumerate(ex.map(run_batch, batches)):
            vol += v
            print(f"  batch {i + 1}/16  {time.time() - t0:.0f}s", flush=True)
    names, _ = demand(graph)
    np.savez_compressed(REF / f"edge_volume_{graph}.npz", volume=vol.astype(np.float32), names=np.array(names))
    print(graph, "done", f"{time.time() - t0:.0f}s", "edges with traffic:", int((vol.sum(1) > 0).sum()), "of", G["E"], flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
