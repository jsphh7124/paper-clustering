"""
Unified entry point for the paper-clustering pipeline.

Stages:
  extract_embed   stages 01 + 02 + 03 + 04 (Python only, no LLM)
  cluster         stages 05 + 06 (Python only, after Haiku tags paper_types)
  render          stages 07 + 08 (Python only, after Haiku names clusters)
  all             run everything (assumes paper_types and cluster_labels are
                  produced by an external Haiku subagent between stages)

Usage from command line:
  python pipeline.py --input <pdf-folder> --stage extract_embed
  python pipeline.py --input <pdf-folder> --stage cluster
  python pipeline.py --input <pdf-folder> --stage render

  # All stages (LLM tagging happens automatically only if you provide
  # placeholder paper_types.json — typically the Claude Code slash command
  # orchestrates this with Haiku subagents)
  python pipeline.py --input <pdf-folder> --stage all
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPT_DIR))

from _common import resolve_output_dir, voice_say  # noqa: E402


def load_module(name: str):
    """Load a stage script module dynamically (their filenames start with digits)."""
    file_map = {
        "01": "01_extract_abstracts.py",
        "02": "02_refine_pseudo.py",
        "03": "03_embed_specter2.py",
        "04": "04_map_to_db.py",
        "05": "05_cluster_analyze.py",
        "06": "06_bridge_overlap.py",
        "07": "07_make_html.py",
        "08": "08_make_report.py",
    }
    fname = file_map[name]
    fpath = SCRIPT_DIR / fname
    spec = importlib.util.spec_from_file_location(f"stage_{name}", str(fpath))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def stage_extract_embed(input_folder: Path, output_dir: Path,
                        db=None, table=None, key_col=None, topic_col=None):
    print("\n[Stage 01] Extract abstracts...", file=sys.stderr)
    load_module("01").run(input_folder, output_dir)

    print("\n[Stage 02] Refine pseudo abstracts...", file=sys.stderr)
    load_module("02").run(input_folder, output_dir)

    print("\n[Stage 03] SPECTER2 embedding...", file=sys.stderr)
    load_module("03").run(input_folder, output_dir)

    print("\n[Stage 04] Map to ground-truth db (optional)...", file=sys.stderr)
    load_module("04").run(input_folder, output_dir,
                          db=db, table=table, key_col=key_col, topic_col=topic_col)

    print("\n[Stage extract_embed] DONE.", file=sys.stderr)
    print("\nNEXT: A paper_types.json must be produced (typically by a Haiku "
          "subagent). Then run --stage cluster.", file=sys.stderr)


def stage_cluster(input_folder: Path, output_dir: Path,
                  cross_refs=None, cross_symbol="⤷"):
    print("\n[Stage 05] Cluster + UMAP...", file=sys.stderr)
    load_module("05").run(input_folder, output_dir)

    print("\n[Stage 06] Cross-reference overlap (optional)...", file=sys.stderr)
    load_module("06").run(input_folder, output_dir,
                          cross_refs=cross_refs, cross_symbol=cross_symbol)

    print("\n[Stage cluster] DONE.", file=sys.stderr)
    print("\nNEXT: A cluster_labels.json must be produced (typically by a Haiku "
          "subagent). Then run --stage render.", file=sys.stderr)


def stage_render(input_folder: Path, output_dir: Path):
    print("\n[Stage 07] Render HTML...", file=sys.stderr)
    load_module("07").run(input_folder, output_dir)

    print("\n[Stage 08] Render markdown report + CSVs...", file=sys.stderr)
    load_module("08").run(input_folder, output_dir)

    print("\n[Stage render] DONE.", file=sys.stderr)
    print(f"\nReport: {output_dir / 'report.md'}", file=sys.stderr)
    voice_say("聚類分析跑完了")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="PDF folder path")
    parser.add_argument("--output", default=None, help="Output directory")
    parser.add_argument("--stage", required=True,
                        choices=["extract_embed", "cluster", "render", "all"])
    parser.add_argument("--db", default=None, help="SQLite ground-truth db path")
    parser.add_argument("--table", default=None)
    parser.add_argument("--key-col", default=None)
    parser.add_argument("--topic-col", default=None)
    parser.add_argument("--cross-refs", default=None,
                        help="Markdown file with cross-category markers")
    parser.add_argument("--cross-symbol", default="⤷",
                        help="Symbol marking cross-category papers (default: ⤷)")
    args = parser.parse_args()

    input_folder = Path(args.input).expanduser().resolve()
    if not input_folder.is_dir():
        raise SystemExit(f"ERROR: {input_folder} is not a directory.")
    output_dir = resolve_output_dir(input_folder, args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Input:  {input_folder}", file=sys.stderr)
    print(f"Output: {output_dir}", file=sys.stderr)

    if args.stage in ("extract_embed", "all"):
        stage_extract_embed(input_folder, output_dir,
                            db=args.db, table=args.table,
                            key_col=args.key_col, topic_col=args.topic_col)

    if args.stage in ("cluster", "all"):
        if args.stage == "all":
            print("\n[NOTE] --stage all assumes paper_types.json was already "
                  "produced (e.g., by a Haiku subagent in Claude Code). "
                  "If not, the cluster stage will still run but without "
                  "the empirical-only filtered version.", file=sys.stderr)
        stage_cluster(input_folder, output_dir,
                      cross_refs=args.cross_refs,
                      cross_symbol=args.cross_symbol)

    if args.stage in ("render", "all"):
        if args.stage == "all":
            print("\n[NOTE] --stage all assumes cluster_labels.json was already "
                  "produced. If not, clusters will be labeled as 'Cluster N'.",
                  file=sys.stderr)
        stage_render(input_folder, output_dir)


if __name__ == "__main__":
    main()
