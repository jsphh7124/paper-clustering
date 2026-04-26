"""
Common utilities for paper-clustering plugin.

- Path resolution (input, output, cache)
- Filename parsing (author / year extraction)
- Auto-detection of SQLite ground-truth db (schema-based)
- Auto-detection of Markdown cross-reference file (symbol-based)
"""
from __future__ import annotations

import json
import re
import sqlite3
import subprocess
from pathlib import Path
from typing import Optional, Tuple, List, Dict


def resolve_output_dir(input_folder: Path, output_arg: Optional[str]) -> Path:
    """Decide output directory.

    If output_arg is given, use it. Otherwise put output next to the input
    folder named '<folder-name>_clustering/'.
    """
    if output_arg:
        return Path(output_arg).expanduser().resolve()
    parent = input_folder.parent
    name = input_folder.name + "_clustering"
    return parent / name


def get_data_dir(output_dir: Path) -> Path:
    """Intermediate JSON / cache files directory."""
    d = output_dir / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_raw_text_dir(output_dir: Path) -> Path:
    """Per-PDF extracted raw text storage."""
    d = output_dir / "data" / "raw_text"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------------------
# Filename parsing
# ---------------------------------------------------------------------------

def parse_filename_to_author_year(filename: str) -> Optional[Tuple[str, int]]:
    """Extract (author_signature, 4-digit-year) from a PDF filename.

    Handles common patterns:
        'Apers et al. (17) Are They Accurate...'    -> ('Apers et al.', 2017)
        '!Nikolaou et al. (21) ...'                 -> ('Nikolaou et al.', 2021)
        '1Crook et al. (11) ...'                    -> ('Crook et al.', 2011)
        'M Bertrand et al. (04) ...'                -> ('Bertrand et al.', 2004)
        '待定Liu et al. (23) ...'                    -> ('Liu et al.', 2023)
        'fiske1990.pdf'                             -> ('Fiske', 1990)

    Returns None if no parse possible.
    """
    base = Path(filename).stem
    base = re.sub(r"^[!\d]+", "", base).strip()
    base = re.sub(r"^待定\s*", "", base).strip()
    base = re.sub(r"^[A-Z]{1,3}\s+(?=[A-Z])", "", base).strip()

    m = re.match(r"^(.+?)\s*\((\d{2,4})\)", base)
    if not m:
        m2 = re.match(r"^([A-Za-z]+)(\d{4})", base)
        if m2:
            return m2.group(1).capitalize(), int(m2.group(2))
        return None

    author = m.group(1).strip()
    year_raw = m.group(2)
    if len(year_raw) == 2:
        y = int(year_raw)
        year = 1900 + y if y >= 70 else 2000 + y
    else:
        year = int(year_raw)
    return author, year


def normalize_author(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[^\w\s&]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def first_surname(author_sig: str) -> str:
    s = normalize_author(author_sig)
    parts = s.split()
    return parts[0] if parts else ""


def normalize_to_key(name: str) -> str:
    """Normalize a filename or citation_key to a comparison key.

    'Cole et al. (2003)' -> 'cole2003'
    'Apers et al. (17) Are They Accurate.pdf' -> 'apers2017'
    """
    parsed = parse_filename_to_author_year(name)
    if not parsed:
        # Try citation_key style
        m = re.match(r"^([A-Za-zÀ-ÿ\s,&\.]+?)\s*\((\d{4})", name.strip())
        if m:
            author = m.group(1).strip().rstrip(",.")
            year = m.group(2)
            first = re.split(r"[,\s&]", author)[0].strip().lower()
            first = re.sub(r"[^\w]", "", first)
            return f"{first}{year}"
        return ""
    author, year = parsed
    first = first_surname(author)
    return f"{first}{year}"


def title_from_filename(filename: str) -> str:
    """Best-effort extraction of paper title from a filename."""
    name = Path(filename).stem
    cleaned = re.sub(r"^[!\d]*\s*[A-ZÅÄÖÉÇÜñ][^()]*\(\d{2,4}\)\s*", "", name)
    cleaned = cleaned.replace("_", " ").strip()
    return cleaned if cleaned else name


# ---------------------------------------------------------------------------
# Auto-detection: SQLite ground-truth db
# ---------------------------------------------------------------------------

KEY_COL_HINTS = ("citation_key", "bibtex_key", "paper_id", "key")
TOPIC_COL_HINTS = ("topic", "category", "tag", "subject", "class")
CONTENT_COL_HINTS = ("title", "abstract")


def _matches_any(col: str, hints: tuple) -> bool:
    cl = col.lower()
    return any(h in cl for h in hints)


def detect_sqlite_groundtruth(input_folder: Path,
                              search_depth_up: int = 3) -> List[Dict]:
    """Scan input_folder and up to N parent levels for SQLite db files
    whose schema matches the ground-truth pattern.

    Returns a list of candidate dicts:
        {db_path, table, key_col, topic_col, title_col?, abstract_col?, score}

    Empty list if no candidates found.
    """
    candidates = []
    search_dirs = [input_folder]
    cur_dir = input_folder
    for _ in range(search_depth_up):
        cur_dir = cur_dir.parent
        if cur_dir == cur_dir.parent:  # filesystem root
            break
        search_dirs.append(cur_dir)

    db_files = set()
    for d in search_dirs:
        if not d.exists() or not d.is_dir():
            continue
        for ext in ("*.db", "*.sqlite", "*.sqlite3"):
            for p in d.rglob(ext):
                if not p.is_file():
                    continue
                try:
                    if p.stat().st_size > 200_000_000:  # skip giant dbs (>200MB)
                        continue
                except OSError:
                    continue
                db_files.add(p.resolve())

    for db_path in db_files:
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
            tables = [r[0] for r in cur.fetchall()]
            for table in tables:
                if table.startswith("sqlite_") or table.endswith("_fts") \
                   or table.endswith("_idx") or table.endswith("_data") \
                   or table.endswith("_docsize") or table.endswith("_config"):
                    continue
                try:
                    cur.execute(f"PRAGMA table_info({table})")
                    cols = [r[1] for r in cur.fetchall()]
                except sqlite3.Error:
                    continue
                key_cols = [c for c in cols if _matches_any(c, KEY_COL_HINTS)]
                topic_cols = [c for c in cols if _matches_any(c, TOPIC_COL_HINTS)]
                content_cols = [c for c in cols if _matches_any(c, CONTENT_COL_HINTS)]
                if key_cols and topic_cols and content_cols:
                    candidates.append({
                        "db_path": str(db_path),
                        "table": table,
                        "key_col": key_cols[0],
                        "topic_col": topic_cols[0],
                        "title_col": next((c for c in cols if c.lower() == "title"), None),
                        "abstract_col": next((c for c in cols if c.lower() == "abstract"), None),
                        "all_cols": cols,
                        "score": len(key_cols) + len(topic_cols) + len(content_cols),
                    })
            conn.close()
        except sqlite3.Error:
            continue

    candidates.sort(key=lambda c: -c["score"])
    return candidates


# ---------------------------------------------------------------------------
# Auto-detection: Markdown cross-reference file
# ---------------------------------------------------------------------------

def detect_markdown_crossrefs(input_folder: Path,
                              symbol: str = "⤷",
                              search_depth_up: int = 3,
                              min_occurrences: int = 5) -> List[Dict]:
    """Scan input_folder and up to N parent levels for .md files that contain
    the cross-reference symbol on at least min_occurrences lines.

    Returns:
        list of {md_path, occurrences, sample_line}
    """
    candidates = []
    search_dirs = [input_folder]
    cur_dir = input_folder
    for _ in range(search_depth_up):
        cur_dir = cur_dir.parent
        if cur_dir == cur_dir.parent:
            break
        search_dirs.append(cur_dir)

    md_files = set()
    for d in search_dirs:
        if not d.exists() or not d.is_dir():
            continue
        for p in d.rglob("*.md"):
            if p.is_file() and p.stat().st_size < 5_000_000:
                md_files.add(p.resolve())

    for md_path in md_files:
        try:
            text = md_path.read_text(errors="ignore")
        except OSError:
            continue
        if symbol not in text:
            continue
        occurrences = text.count(symbol)
        if occurrences < min_occurrences:
            continue
        sample = ""
        for line in text.splitlines():
            if symbol in line:
                sample = line.strip()[:200]
                break
        candidates.append({
            "md_path": str(md_path),
            "occurrences": occurrences,
            "sample_line": sample,
        })

    candidates.sort(key=lambda c: -c["occurrences"])
    return candidates


# ---------------------------------------------------------------------------
# I/O helpers
# ---------------------------------------------------------------------------

def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2))


def read_json(path: Path):
    return json.loads(path.read_text())


def voice_say(msg: str) -> None:
    """Best-effort voice notification (macOS / Linux say.sh).

    Fire-and-forget via subprocess.Popen so we don't block the pipeline.
    """
    say_script = Path.home() / ".claude/scripts/say.sh"
    if say_script.exists():
        try:
            subprocess.Popen(
                ["bash", str(say_script), msg],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="_common.py self-test")
    parser.add_argument("--input", required=True, help="PDF folder to scan")
    parser.add_argument("--cross-symbol", default="⤷")
    args = parser.parse_args()

    input_folder = Path(args.input).expanduser().resolve()
    print(f"Input folder: {input_folder}")

    print("\n--- SQLite candidates ---")
    db_cands = detect_sqlite_groundtruth(input_folder)
    for c in db_cands:
        print(f"  {c['db_path']}::{c['table']}")
        print(f"    key={c['key_col']}, topic={c['topic_col']}, score={c['score']}")

    print("\n--- Markdown cross-ref candidates ---")
    md_cands = detect_markdown_crossrefs(input_folder, symbol=args.cross_symbol)
    for c in md_cands:
        print(f"  {c['md_path']} ({c['occurrences']} occurrences)")
        print(f"    sample: {c['sample_line']}")
