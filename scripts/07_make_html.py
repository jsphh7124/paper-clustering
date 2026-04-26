"""
Stage 7: Generate interactive UMAP scatter plots (one per version).

Input:
  <output>/data/clustering_result.json
  <output>/data/cluster_labels.json   (optional, from Haiku subagent)

Output:
  <output>/cluster_map_all.html
  <output>/cluster_map_empirical_only.html  (if empirical_only version exists)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import resolve_output_dir, get_data_dir, read_json  # noqa: E402


def make_plot(version_data, version_name: str, cluster_labels: dict, out_dir: Path):
    import plotly.graph_objects as go
    import plotly.express as px

    files = version_data["files"]
    coords = version_data["umap"]
    cluster_ids = version_data["labels"]
    gt_topics = version_data.get("gt_topics") or [None] * len(files)
    bridges = {b["file"]: b["betweenness"] for b in version_data["bridges"]}

    palette = px.colors.qualitative.Bold + px.colors.qualitative.Pastel

    hover_texts = []
    for f, c, gt in zip(files, cluster_ids, gt_topics):
        bw = bridges.get(f, 0)
        is_bridge = "★ Bridge " if f in bridges else ""
        ck_label = cluster_labels.get(str(c), {}).get("label", f"Cluster {c}")
        short = f if len(f) <= 80 else f[:80] + "..."
        gt_str = gt if gt else "(no DB match)"
        hover_texts.append(
            f"{is_bridge}<b>{short}</b><br>"
            f"Cluster {c}: {ck_label}<br>"
            f"DB topic: {gt_str}<br>"
            f"Betweenness: {bw:.3f}"
        )

    fig = go.Figure()
    for cid in sorted(set(cluster_ids)):
        idx = [i for i, c in enumerate(cluster_ids) if c == cid]
        ck_label = cluster_labels.get(str(cid), {}).get("label", f"Cluster {cid}")
        fig.add_trace(go.Scatter(
            x=[coords[i][0] for i in idx],
            y=[coords[i][1] for i in idx],
            mode="markers",
            name=f"C{cid}: {ck_label[:40]} (n={len(idx)})",
            marker=dict(
                color=palette[cid % len(palette)],
                size=[16 if files[i] in bridges else 9 for i in idx],
                line=dict(width=[2 if files[i] in bridges else 0.5 for i in idx],
                          color=["black" if files[i] in bridges else "gray"
                                 for i in idx]),
                symbol=["star" if files[i] in bridges else "circle" for i in idx],
            ),
            text=[hover_texts[i] for i in idx],
            hovertemplate="%{text}<extra></extra>",
        ))

    fig.update_layout(
        title=f"Paper Clustering — UMAP ({version_name})<br>"
              f"<sub>★ = top-15 betweenness bridges</sub>",
        xaxis_title="UMAP-1", yaxis_title="UMAP-2",
        width=1200, height=800,
        legend=dict(font=dict(size=10), itemsizing="constant"),
        hoverlabel=dict(bgcolor="white", font_size=11),
    )
    out_file = out_dir / f"cluster_map_{version_name}.html"
    fig.write_html(str(out_file), include_plotlyjs="cdn")
    print(f"  Saved: {out_file}", file=sys.stderr)


def run(input_folder: Path, output_dir: Path) -> dict:
    data_dir = get_data_dir(output_dir)
    result_file = data_dir / "clustering_result.json"
    if not result_file.exists():
        raise SystemExit("ERROR: clustering_result.json not found. Run stage 05 first.")

    data = read_json(result_file)
    labels_file = data_dir / "cluster_labels.json"
    labels_data = read_json(labels_file) if labels_file.exists() else {"all": {}, "empirical_only": {}}

    output_dir.mkdir(parents=True, exist_ok=True)
    made = []
    for version in ["all", "empirical_only"]:
        v_data = data.get(version)
        if not v_data:
            continue
        labs = labels_data.get(version, {})
        make_plot(v_data, version, labs, output_dir)
        made.append(f"cluster_map_{version}.html")
    return {"files": made}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    inp = Path(args.input).expanduser().resolve()
    out = resolve_output_dir(inp, args.output)
    run(inp, out)
