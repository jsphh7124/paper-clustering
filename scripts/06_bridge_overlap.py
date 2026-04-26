"""
Stage 6 (optional): Compare algorithmic bridges vs human-marked cross-references.

Human marker: any line in a Markdown file containing the cross-symbol
(default ⤷; configurable via --cross-symbol). Papers appearing on such
lines (within | tables or any context) are extracted as candidate human
bridges.

Input:
  <output>/data/clustering_result.json
  --cross-refs <path>    explicit md file path; auto-detected if omitted
  --cross-symbol <sym>   default '⤷'

Output:
  <output>/data/bridge_overlap.json
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent))
from _common import (  # noqa: E402
    resolve_output_dir, get_data_dir, read_json, write_json,
    detect_markdown_crossrefs, normalize_to_key,
)


def parse_md_cross_refs(md_path: Path, symbol: str) -> Counter:
    """Extract papers marked with the cross-symbol in any markdown line.

    Strategy: in any line containing the symbol, extract citation-like
    patterns 'Author (year)' anywhere in the line.
    """
    text = md_path.read_text(errors="ignore")
    counter: Counter = Counter()
    citation_pat = re.compile(r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\s,&\.\-]+?)\s*\((\d{4})\)")
    # Also handle markdown table form: |  Paper  |  ⤷ ... |
    md_table_pat = re.compile(rf"^\|\s*([^|]+?)\s*\|\s*({re.escape(symbol)}[^|]*)\|",
                              re.MULTILINE)
    for paper, _ in md_table_pat.findall(text):
        counter[paper.strip()] += 1

    # Also: any non-table line containing the symbol — extract Author (year)
    for line in text.splitlines():
        if symbol not in line:
            continue
        if line.lstrip().startswith("|"):
            continue  # already handled
        for m in citation_pat.finditer(line):
            cite = f"{m.group(1).strip()} ({m.group(2)})"
            counter[cite] += 1
    return counter


def run(input_folder: Path, output_dir: Path,
        cross_refs: Optional[str] = None,
        cross_symbol: str = "⤷") -> dict:
    data_dir = get_data_dir(output_dir)
    result_file = data_dir / "clustering_result.json"
    if not result_file.exists():
        raise SystemExit("ERROR: clustering_result.json not found. Run stage 05 first.")

    if cross_refs:
        md_path = Path(cross_refs).expanduser().resolve()
        if not md_path.exists():
            print(f"[stage 06] {md_path} does not exist. Skipping.", file=sys.stderr)
            write_json(data_dir / "bridge_overlap.json", {})
            return {"skipped": True, "reason": "explicit-path-missing"}
    else:
        candidates = detect_markdown_crossrefs(input_folder, symbol=cross_symbol)
        if not candidates:
            print("[stage 06] No markdown cross-ref file detected. Skipping.",
                  file=sys.stderr)
            write_json(data_dir / "bridge_overlap.json", {})
            return {"skipped": True, "reason": "no-md-detected"}
        md_path = Path(candidates[0]["md_path"])
        print(f"[stage 06] Auto-detected cross-refs: {md_path} "
              f"({candidates[0]['occurrences']} occurrences of '{cross_symbol}')",
              file=sys.stderr)

    cross_refs_counter = parse_md_cross_refs(md_path, cross_symbol)
    bridge_humans = {normalize_to_key(p): (p, n)
                     for p, n in cross_refs_counter.items()
                     if normalize_to_key(p)}
    print(f"  Found {len(bridge_humans)} normalized human cross-refs",
          file=sys.stderr)

    result = read_json(result_file)
    overlap_report = {}
    for version in ["all", "empirical_only"]:
        v_data = result.get(version)
        if not v_data:
            continue
        bridges_alg = v_data["bridges"]
        details = []
        for b in bridges_alg:
            n = normalize_to_key(b["file"])
            details.append({
                "file": b["file"], "norm": n,
                "betweenness": b["betweenness"], "cluster": b["cluster"],
                "in_human_bridges": n in bridge_humans,
                "human_xref_count": bridge_humans.get(n, ("", 0))[1],
            })
        match_count = sum(1 for d in details if d["in_human_bridges"])
        overlap_report[version] = {
            "algo_top_bridges": details,
            "algo_top_in_human_set": match_count,
            "out_of": len(bridges_alg),
            "human_total_unique": len(bridge_humans),
        }
        print(f"  [{version}] top {len(bridges_alg)} bridges in human set: "
              f"{match_count}/{len(bridges_alg)}", file=sys.stderr)

    out = {
        "md_source": str(md_path),
        "cross_symbol": cross_symbol,
        "human_bridges_normalized": {
            k: {"orig": v[0], "xref_count": v[1]} for k, v in bridge_humans.items()
        },
        "overlap_by_version": overlap_report,
    }
    out_file = data_dir / "bridge_overlap.json"
    write_json(out_file, out)
    print(f"Saved -> {out_file}", file=sys.stderr)
    return {"out_file": str(out_file)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", default=None)
    parser.add_argument("--cross-refs", default=None)
    parser.add_argument("--cross-symbol", default="⤷")
    args = parser.parse_args()
    inp = Path(args.input).expanduser().resolve()
    out = resolve_output_dir(inp, args.output)
    run(inp, out, cross_refs=args.cross_refs, cross_symbol=args.cross_symbol)
