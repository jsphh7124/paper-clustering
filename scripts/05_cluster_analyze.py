"""
Stage 5: Cluster + bridge + UMAP analysis.

- k-NN graph (cosine similarity, k=10)
- Leiden clustering at multiple resolutions; pick best by NMI if ground truth
  available, else by modularity
- Betweenness centrality -> top-N bridges
- UMAP 2D coords for visualization
- Two versions: all papers / empirical-only (excludes review + meta_analysis)

Input:
  <output>/data/embeddings.npy        (from stage 03)
  <output>/data/embeddings_files.json (from stage 03)
  <output>/data/abstracts.json
  <output>/data/paper_types.json   (from Haiku subagent)
  <output>/data/file_to_db.json    (optional, from stage 04)

Output:
  <output>/data/clustering_result.json
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from collections import Counter, defaultdict

sys.path.insert(0, str(Path(__file__).parent))
from _common import (  # noqa: E402
    resolve_output_dir, get_data_dir, read_json, write_json,
)


def build_knn_graph(X, k: int = 10):
    import numpy as np
    import networkx as nx
    from sklearn.metrics.pairwise import cosine_similarity
    sim = cosine_similarity(X)
    np.fill_diagonal(sim, 0.0)
    n = X.shape[0]
    G = nx.Graph()
    for i in range(n):
        G.add_node(i)
    for i in range(n):
        top_k = np.argsort(-sim[i])[:k]
        for j in top_k:
            w = float(sim[i, j])
            if w > 0:
                if G.has_edge(i, j):
                    G[i][j]["weight"] = max(G[i][j]["weight"], w)
                else:
                    G.add_edge(i, j, weight=w)
    return G


def nx_to_igraph(G_nx):
    import igraph as ig
    n = G_nx.number_of_nodes()
    edges = []
    weights = []
    for u, v, d in G_nx.edges(data=True):
        edges.append((u, v))
        weights.append(d.get("weight", 1.0))
    g = ig.Graph(n=n, edges=edges, directed=False)
    g.es["weight"] = weights
    return g


def run_leiden(G_nx, resolution: float = 1.0):
    import leidenalg as la
    g = nx_to_igraph(G_nx)
    partition = la.find_partition(
        g, la.RBConfigurationVertexPartition,
        weights=g.es["weight"], resolution_parameter=resolution, seed=42,
    )
    return list(partition.membership)


def compute_betweenness(G_nx, top_n: int = 15):
    import networkx as nx
    bc = nx.betweenness_centrality(G_nx, weight="weight", normalized=True)
    sorted_bc = sorted(bc.items(), key=lambda x: -x[1])
    return sorted_bc[:top_n]


def umap_2d(X, seed: int = 42):
    import umap
    reducer = umap.UMAP(
        n_neighbors=15, min_dist=0.1, n_components=2,
        metric="cosine", random_state=seed,
    )
    return reducer.fit_transform(X)


def cluster_topic_overlap(cluster_labels, gt_topics):
    cluster_to_topics = defaultdict(Counter)
    for cl, gt in zip(cluster_labels, gt_topics):
        if gt:
            cluster_to_topics[cl][gt] += 1
    summary = {}
    for cl, counter in cluster_to_topics.items():
        total = sum(counter.values())
        top = counter.most_common(3)
        summary[int(cl)] = {
            "size_with_gt": total,
            "top_topics": [{"topic": t, "count": c, "ratio": round(c / total, 2)}
                           for t, c in top],
        }
    return summary


def graph_modularity(G_nx, labels):
    import networkx as nx
    communities = defaultdict(set)
    for i, l in enumerate(labels):
        communities[l].add(i)
    return nx.community.modularity(G_nx, communities.values(), weight="weight")


def run_pipeline_one(X, files, gt_topics, label, mask_indices=None):
    from sklearn.metrics import normalized_mutual_info_score, adjusted_rand_score
    if mask_indices is not None:
        X_sub = X[mask_indices]
        files_sub = [files[i] for i in mask_indices]
        gt_sub = [gt_topics[i] for i in mask_indices]
    else:
        X_sub = X
        files_sub = files
        gt_sub = gt_topics

    print(f"\n=== Pipeline [{label}]: N={len(files_sub)} ===", file=sys.stderr)

    G = build_knn_graph(X_sub, k=10)
    print(f"  Graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges",
          file=sys.stderr)

    has_gt = any(gt_sub)
    results_by_res = {}
    for res in [0.5, 1.0, 1.5, 2.0]:
        labs = run_leiden(G, resolution=res)
        n_clusters = len(set(labs))
        nmi = ari = float("nan")
        if has_gt:
            valid = [(l, t) for l, t in zip(labs, gt_sub) if t]
            if valid:
                nmi = normalized_mutual_info_score(
                    [v[1] for v in valid], [v[0] for v in valid])
                ari = adjusted_rand_score(
                    [v[1] for v in valid], [v[0] for v in valid])
        modularity = graph_modularity(G, labs)
        results_by_res[res] = {
            "n_clusters": n_clusters, "nmi": nmi, "ari": ari,
            "modularity": modularity, "labels": labs,
        }
        print(f"  res={res}: n_clusters={n_clusters}, "
              f"NMI={nmi:.3f}, ARI={ari:.3f}, mod={modularity:.3f}",
              file=sys.stderr)

    if has_gt:
        best_res = max(results_by_res, key=lambda r:
                       (results_by_res[r]["nmi"]
                        if not math.isnan(results_by_res[r]["nmi"]) else -1))
    else:
        best_res = max(results_by_res, key=lambda r: results_by_res[r]["modularity"])
    best = results_by_res[best_res]
    print(f"  -> Best resolution: {best_res}", file=sys.stderr)

    top_bridges = compute_betweenness(G, top_n=15)
    bridges = [{"file": files_sub[idx], "betweenness": round(score, 4),
                "cluster": int(best["labels"][idx])}
               for idx, score in top_bridges]

    coords = umap_2d(X_sub)
    overlap = cluster_topic_overlap(best["labels"], gt_sub) if has_gt else {}

    return {
        "label": label, "n_papers": len(files_sub),
        "files": files_sub, "labels": best["labels"],
        "best_resolution": best_res,
        "results_by_resolution": {
            str(r): {"n_clusters": v["n_clusters"], "nmi": v["nmi"],
                     "ari": v["ari"], "modularity": v["modularity"]}
            for r, v in results_by_res.items()
        },
        "bridges": bridges, "umap": coords.tolist(),
        "cluster_topic_overlap": overlap, "gt_topics": gt_sub,
        "has_groundtruth": has_gt,
    }


def run(input_folder: Path, output_dir: Path) -> dict:
    import numpy as np
    data_dir = get_data_dir(output_dir)
    npy_file = data_dir / "embeddings.npy"
    files_file = data_dir / "embeddings_files.json"
    if not npy_file.exists() or not files_file.exists():
        raise SystemExit("ERROR: embeddings not found. Run stage 03 first.")

    X = np.load(npy_file).astype("float32")
    files = read_json(files_file)

    types_file = data_dir / "paper_types.json"
    types = {}
    if types_file.exists():
        types = {r["file"]: r["paper_type"] for r in read_json(types_file)}

    map_file = data_dir / "file_to_db.json"
    if map_file.exists():
        mapping_list = read_json(map_file)
        mapping = {r["file"]: r for r in mapping_list} if mapping_list else {}
    else:
        mapping = {}

    gt_topics = [(mapping.get(f) or {}).get("topic_category") for f in files]
    n_with_gt = sum(1 for t in gt_topics if t)
    print(f"Papers with ground-truth topic_category: {n_with_gt}/{len(files)}",
          file=sys.stderr)

    result_all = run_pipeline_one(X, files, gt_topics, label="all")

    keep = [i for i, f in enumerate(files)
            if types.get(f) not in ("review", "meta_analysis")]
    if len(keep) >= 30 and len(keep) < len(files):
        result_filt = run_pipeline_one(X, files, gt_topics, label="empirical_only",
                                       mask_indices=keep)
    else:
        result_filt = None

    output = {
        "all": result_all,
        "empirical_only": result_filt,
        "n_total": len(files),
        "n_with_gt": n_with_gt,
        "type_distribution": dict(Counter(types.values())) if types else {},
    }

    out_file = data_dir / "clustering_result.json"
    write_json(out_file, output)
    print(f"\nSaved -> {out_file}", file=sys.stderr)
    return {"out_file": str(out_file)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    inp = Path(args.input).expanduser().resolve()
    out = resolve_output_dir(inp, args.output)
    run(inp, out)
