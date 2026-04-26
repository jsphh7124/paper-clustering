"""
Stage 4 (optional): Map PDF filenames to SQLite ground-truth.

Schema-based: not hardcoded to specific column names. Uses key/topic
columns auto-detected by _common.detect_sqlite_groundtruth, or
explicitly specified via CLI args.

Input:
  <output>/data/abstracts.json
  --db <path>      SQLite db (or auto-detected from input folder neighborhood)
  --table <name>   table name (auto-detected if --db is auto)
  --key-col <col>  primary key column (auto-detected)
  --topic-col <col> topic / category column (auto-detected)

Output:
  <output>/data/file_to_db.json
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from pathlib import Path
from typing import List, Dict, Optional

sys.path.insert(0, str(Path(__file__).parent))
from _common import (  # noqa: E402
    resolve_output_dir, get_data_dir, read_json, write_json,
    parse_filename_to_author_year, normalize_author, first_surname,
    detect_sqlite_groundtruth,
)


def load_db_index(db_path: str, table: str,
                  key_col: str, topic_col: str) -> List[Dict]:
    """Load (citation_key, year-if-derivable, topic) triples from db."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cur = conn.cursor()
    cur.execute(f"SELECT {key_col}, {topic_col} FROM {table}")
    rows = cur.fetchall()
    conn.close()

    db_index = []
    for ck, tc in rows:
        if not ck:
            continue
        parsed = parse_filename_to_author_year(ck)
        if parsed:
            author, db_year = parsed
        else:
            m = re.match(r"^(.+?)\s*\((\d{4})\)", ck.strip())
            if m:
                author = m.group(1).strip()
                db_year = int(m.group(2))
            else:
                author = ck
                db_year = None
        db_index.append({
            "citation_key": ck,
            "db_year": db_year,
            "topic_category": tc,
            "first_surname": first_surname(author),
            "norm_author": normalize_author(author),
        })
    return db_index


def match_file_to_db(rec_file: str, db_index: List[Dict]) -> Dict:
    """Try to match a PDF filename to a db entry."""
    parsed = parse_filename_to_author_year(rec_file)
    if not parsed:
        return {"file": rec_file, "citation_key": None, "topic_category": None,
                "match_method": "filename_unparseable"}
    author, year = parsed
    f_surname = first_surname(author)
    f_norm = normalize_author(author)

    cands = [d for d in db_index
             if d["first_surname"] == f_surname and d["db_year"] == year]
    if len(cands) == 1:
        return {"file": rec_file, "citation_key": cands[0]["citation_key"],
                "topic_category": cands[0]["topic_category"],
                "match_method": "surname_year_exact"}

    cands_fuzzy = [d for d in db_index
                   if d["first_surname"] == f_surname
                   and d["db_year"] is not None
                   and abs(d["db_year"] - year) <= 1]
    if len(cands_fuzzy) == 1:
        return {"file": rec_file, "citation_key": cands_fuzzy[0]["citation_key"],
                "topic_category": cands_fuzzy[0]["topic_category"],
                "match_method": "surname_year_fuzzy"}

    if cands:
        for c in cands:
            if c["norm_author"] == f_norm:
                return {"file": rec_file, "citation_key": c["citation_key"],
                        "topic_category": c["topic_category"],
                        "match_method": "author_year_full_match"}

    return {"file": rec_file, "citation_key": None, "topic_category": None,
            "match_method": "no_match",
            "filename_parsed": {"author": author, "year": year}}


def run(input_folder: Path, output_dir: Path,
        db: Optional[str] = None,
        table: Optional[str] = None,
        key_col: Optional[str] = None,
        topic_col: Optional[str] = None) -> dict:
    data_dir = get_data_dir(output_dir)
    abstracts_file = data_dir / "abstracts.json"
    if not abstracts_file.exists():
        raise SystemExit("ERROR: abstracts.json not found. Run stage 01 first.")

    abstracts = read_json(abstracts_file)

    # Resolve db config: explicit override > auto-detect
    if db:
        db_path = str(Path(db).expanduser().resolve())
        if not (table and key_col and topic_col):
            print("ERROR: when --db is specified, also pass --table, --key-col, --topic-col",
                  file=sys.stderr)
            return {"matched": 0, "skipped": True, "reason": "incomplete-db-args"}
        cfg = {"db_path": db_path, "table": table,
               "key_col": key_col, "topic_col": topic_col}
    else:
        candidates = detect_sqlite_groundtruth(input_folder)
        if not candidates:
            print("[stage 04] No SQLite ground-truth detected. Skipping.",
                  file=sys.stderr)
            write_json(data_dir / "file_to_db.json", [])
            return {"matched": 0, "skipped": True, "reason": "no-db"}
        cfg = candidates[0]
        print(f"[stage 04] Auto-detected db: {cfg['db_path']}::{cfg['table']}",
              file=sys.stderr)
        print(f"           key_col={cfg['key_col']}, topic_col={cfg['topic_col']}",
              file=sys.stderr)

    db_index = load_db_index(cfg["db_path"], cfg["table"],
                             cfg["key_col"], cfg["topic_col"])
    print(f"  Loaded {len(db_index)} db rows", file=sys.stderr)

    results = []
    matched = 0
    for r in abstracts:
        match = match_file_to_db(r["file"], db_index)
        results.append(match)
        if match["citation_key"] is not None:
            matched += 1

    out_file = data_dir / "file_to_db.json"
    write_json(out_file, results)
    print(f"Matched: {matched} / {len(abstracts)}", file=sys.stderr)
    return {"matched": matched, "total": len(abstracts),
            "out_file": str(out_file), "db_config": cfg}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", default=None)
    parser.add_argument("--db", default=None)
    parser.add_argument("--table", default=None)
    parser.add_argument("--key-col", default=None)
    parser.add_argument("--topic-col", default=None)
    args = parser.parse_args()
    inp = Path(args.input).expanduser().resolve()
    out = resolve_output_dir(inp, args.output)
    run(inp, out, db=args.db, table=args.table,
        key_col=args.key_col, topic_col=args.topic_col)
