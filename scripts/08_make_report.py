"""
Stage 8: Generate the final markdown report + bridge CSVs.

Input:
  <output>/data/abstracts.json
  <output>/data/clustering_result.json
  <output>/data/cluster_labels.json   (optional)
  <output>/data/file_to_db.json        (optional)
  <output>/data/bridge_overlap.json    (optional)
  <output>/data/paper_types.json       (optional)

Output:
  <output>/report.md
  <output>/bridges_all.csv
  <output>/bridges_empirical_only.csv  (if applicable)
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _common import resolve_output_dir, get_data_dir, read_json  # noqa: E402


def write_bridges_csv(version_data, overlap_data, mapping, types,
                      out_file: Path) -> None:
    bridges = version_data["bridges"]
    algo_details = (overlap_data or {}).get("algo_top_bridges", [])
    algo_by_file = {a["file"]: a for a in algo_details}

    with open(out_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "rank", "file", "betweenness", "cluster_id",
            "paper_type", "db_citation_key", "db_topic_category",
            "in_human_cross_refs", "human_xref_count",
        ])
        for i, b in enumerate(bridges, 1):
            m = mapping.get(b["file"], {})
            a = algo_by_file.get(b["file"], {})
            writer.writerow([
                i, b["file"], b["betweenness"], b["cluster"],
                types.get(b["file"], ""),
                m.get("citation_key", "") or "",
                m.get("topic_category", "") or "",
                "✓" if a.get("in_human_bridges") else "",
                a.get("human_xref_count", 0),
            ])


def render_version_section(version, v_data, labels, overlap, mapping):
    lines = []
    lines.append(f"### {version}")
    lines.append("")
    lines.append(f"- Number of papers: **{v_data['n_papers']}**")
    lines.append(f"- Best resolution: {v_data['best_resolution']}")

    n_clusters = len(set(v_data["labels"]))
    lines.append(f"- Number of clusters: {n_clusters}")

    if v_data.get("has_groundtruth"):
        rr = v_data["results_by_resolution"]
        best_r_str = str(v_data["best_resolution"])
        best_metrics = rr.get(best_r_str, {})
        nmi = best_metrics.get("nmi", float("nan"))
        ari = best_metrics.get("ari", float("nan"))
        if not math.isnan(nmi):
            lines.append(f"- NMI vs ground truth: **{nmi:.3f}**")
        if not math.isnan(ari):
            lines.append(f"- ARI vs ground truth: {ari:.3f}")

    if overlap:
        m_count = overlap.get("algo_top_in_human_set", 0)
        m_total = overlap.get("out_of", 0)
        lines.append(f"- Top-{m_total} bridges overlapping with human cross-refs: "
                     f"**{m_count}/{m_total}**")

    lines.append("")
    lines.append("#### Cluster summary")
    lines.append("")
    lines.append("| Cluster | Label | n | Top GT topic |")
    lines.append("|---|---|---|---|")

    cluster_sizes = Counter(v_data["labels"])
    overlap_data = v_data.get("cluster_topic_overlap", {})
    for cid in sorted(cluster_sizes.keys()):
        label = labels.get(str(cid), {}).get("label", "—")
        n = cluster_sizes[cid]
        top_topic = "—"
        if str(cid) in overlap_data or cid in overlap_data:
            info = overlap_data.get(str(cid)) or overlap_data.get(cid) or {}
            tops = info.get("top_topics", [])
            if tops:
                t = tops[0]
                top_topic = f"{t['topic']} ({int(t['ratio']*100)}%)"
        lines.append(f"| C{cid} | {label} | {n} | {top_topic} |")

    lines.append("")
    lines.append("#### Top 15 bridges")
    lines.append("")
    lines.append("| Rank | Paper | bw | C | ⤷ |")
    lines.append("|---|---|---|---|---|")
    overlap_details = (overlap or {}).get("algo_top_bridges", [])
    overlap_by_file = {d["file"]: d for d in overlap_details}
    for i, b in enumerate(v_data["bridges"], 1):
        short = b["file"]
        if len(short) > 80:
            short = short[:80] + "..."
        d = overlap_by_file.get(b["file"], {})
        mark = "✓" if d.get("in_human_bridges") else ""
        lines.append(f"| {i} | {short} | {b['betweenness']:.3f} "
                     f"| {b['cluster']} | {mark} |")
    lines.append("")
    return lines


def run(input_folder: Path, output_dir: Path) -> dict:
    data_dir = get_data_dir(output_dir)
    if not (data_dir / "clustering_result.json").exists():
        raise SystemExit("ERROR: clustering_result.json not found. Run stage 05 first.")

    abstracts = read_json(data_dir / "abstracts.json")
    cluster_result = read_json(data_dir / "clustering_result.json")
    labels = read_json(data_dir / "cluster_labels.json") \
        if (data_dir / "cluster_labels.json").exists() else {"all": {}, "empirical_only": {}}
    overlap = read_json(data_dir / "bridge_overlap.json") \
        if (data_dir / "bridge_overlap.json").exists() else {}
    mapping_list = read_json(data_dir / "file_to_db.json") \
        if (data_dir / "file_to_db.json").exists() else []
    mapping = {r["file"]: r for r in mapping_list} if mapping_list else {}
    types_list = read_json(data_dir / "paper_types.json") \
        if (data_dir / "paper_types.json").exists() else []
    types = {r["file"]: r["paper_type"] for r in types_list} if types_list else {}

    # CSVs
    overlap_by_v = (overlap or {}).get("overlap_by_version", {})
    for version in ["all", "empirical_only"]:
        v_data = cluster_result.get(version)
        if not v_data:
            continue
        out_csv = output_dir / f"bridges_{version}.csv"
        write_bridges_csv(v_data, overlap_by_v.get(version, {}),
                          mapping, types, out_csv)
        print(f"  Saved: {out_csv}", file=sys.stderr)

    # Markdown report
    today = date.today().isoformat()
    extract_status = Counter(r["status"] for r in abstracts)

    md = []
    md.append("# Paper Clustering Report")
    md.append("")
    md.append(f"**Generated:** {today}")
    md.append(f"**Input folder:** `{input_folder}`")
    md.append("")

    md.append("## Summary")
    md.append("")
    md.append(f"- Total papers processed: **{cluster_result['n_total']}**")
    md.append(f"- Papers with ground-truth topic: {cluster_result['n_with_gt']}")
    md.append(f"- Abstract extraction: {dict(extract_status)}")
    if types:
        md.append(f"- Paper types: {dict(Counter(types.values()))}")
    if overlap and overlap.get("md_source"):
        md.append(f"- Cross-refs source: `{overlap['md_source']}` "
                  f"(symbol `{overlap.get('cross_symbol', '⤷')}`)")
    md.append("")

    for version in ["all", "empirical_only"]:
        v_data = cluster_result.get(version)
        if not v_data:
            continue
        md.append(f"## Version: {version}")
        md.append("")
        md.extend(render_version_section(
            version, v_data,
            labels.get(version, {}),
            overlap_by_v.get(version, {}),
            mapping))

    md.append("## Notes & Limitations")
    md.append("")
    md.append("- SPECTER2 captures topic similarity, not study design.")
    md.append("- Review papers may dominate betweenness (\"fake bridges\"); the "
              "empirical_only version excludes review + meta_analysis types.")
    md.append("- Cluster labels are LLM-generated and approximate; verify against "
              "cluster member lists.")
    md.append("- NMI/ARI low values may reflect genuine topic overlap rather "
              "than algorithm error.")
    md.append("")

    md.append("## Output files")
    md.append("")
    md.append(f"- `cluster_map_all.html` — interactive UMAP scatter (all papers)")
    if cluster_result.get("empirical_only"):
        md.append(f"- `cluster_map_empirical_only.html` — UMAP excluding "
                  f"reviews/meta-analyses")
    md.append(f"- `bridges_all.csv` — top-15 bridges (all)")
    if cluster_result.get("empirical_only"):
        md.append(f"- `bridges_empirical_only.csv` — top-15 bridges (empirical only)")
    md.append(f"- `data/` — intermediate JSONs (re-run cache)")
    md.append("")

    out_md = output_dir / "report.md"
    out_md.write_text("\n".join(md))
    print(f"Saved: {out_md}", file=sys.stderr)
    return {"report": str(out_md)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    inp = Path(args.input).expanduser().resolve()
    out = resolve_output_dir(inp, args.output)
    run(inp, out)
