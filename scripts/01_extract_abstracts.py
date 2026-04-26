"""
Stage 1: Extract abstracts from PDFs in <input> folder.

6-layer fallback chain:
  L1: pdftotext -layout + Abstract-label regex
  L2: pdfplumber first 3 pages + Abstract-label regex
  L_pseudo: first 800-char chunk after title (refined later by stage 02)

Output:
  <output>/data/abstracts.json   list of paper records
  <output>/data/raw_text/*.txt   per-PDF extracted text (kept for stage 02)
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Optional, Tuple

# Allow running both as a script and as a module from pipeline.py
sys.path.insert(0, str(Path(__file__).parent))
from _common import (  # noqa: E402
    resolve_output_dir, get_data_dir, get_raw_text_dir,
    title_from_filename, write_json,
)

MIN_ABSTRACT = 80
MAX_ABSTRACT = 4000


def find_abstract_in_text(text: str) -> Optional[str]:
    """Heuristic: find Abstract section in extracted text."""
    if not text:
        return None
    text_clean = re.sub(r"[ \t]+", " ", text)
    patterns = [
        r"(?is)\babstract\b[\s:.\n]{0,5}(.+?)(?=\n\s*(?:keywords?|key\s*words|introduction|1\.\s|1\s|\bI\.\s|background)\b)",
        r"(?is)摘\s*要[\s:.\n]{0,5}(.+?)(?=\n\s*(?:關鍵|key|introduction|1\.))",
        r"(?is)\babstract\b[\s:.\n]{0,5}(.{200,3000}?)(?:\n\s*\n)",
    ]
    for pat in patterns:
        m = re.search(pat, text_clean)
        if m:
            cand = m.group(1).strip()
            cand = re.sub(r"\s+", " ", cand)
            if MIN_ABSTRACT <= len(cand) <= MAX_ABSTRACT:
                return cand
    return None


def extract_with_pdftotext(pdf: Path,
                           raw_dir: Path) -> Tuple[Optional[str], str]:
    try:
        result = subprocess.run(
            ["pdftotext", "-layout", str(pdf), "-"],
            capture_output=True, timeout=60, text=True,
        )
        text = result.stdout
        abs_text = find_abstract_in_text(text)
        # Save raw text for downstream stages
        raw_file = raw_dir / (pdf.stem + ".txt")
        try:
            raw_file.write_text(text[:30000])
        except OSError:
            pass
        return abs_text, text[:5000]
    except (OSError, subprocess.SubprocessError) as e:
        return None, f"ERR pdftotext: {e}"


def extract_with_pdfplumber(pdf: Path) -> Tuple[Optional[str], str]:
    try:
        import pdfplumber
        with pdfplumber.open(str(pdf)) as p:
            pages = []
            for pg in p.pages[:3]:
                t = pg.extract_text() or ""
                pages.append(t)
            text = "\n".join(pages)
            return find_abstract_in_text(text), text[:5000]
    except Exception as e:  # noqa: BLE001 (pdfplumber raises various errors)
        return None, f"ERR pdfplumber: {e}"


def fallback_first_chunk(head_text: str) -> Optional[str]:
    if not head_text or len(head_text) < 200:
        return None
    chunk = head_text[200:1200].strip()
    chunk = re.sub(r"\s+", " ", chunk)
    if len(chunk) >= MIN_ABSTRACT:
        return chunk
    return None


def run(input_folder: Path, output_dir: Path) -> dict:
    raw_dir = get_raw_text_dir(output_dir)
    data_dir = get_data_dir(output_dir)

    pdfs = sorted([p for p in input_folder.rglob("*.pdf")
                   if not p.name.startswith(".")])
    print(f"Found {len(pdfs)} PDFs in {input_folder}", file=sys.stderr)
    if not pdfs:
        raise SystemExit("ERROR: no PDFs found in input folder.")

    results = []
    counts = {"L1": 0, "L2": 0, "L_pseudo": 0, "needs_manual": 0}

    for i, pdf in enumerate(pdfs, 1):
        rel = pdf.relative_to(input_folder)
        rec = {
            "file": str(rel),
            "abs_path": str(pdf),
            "subfolder": rel.parts[0] if len(rel.parts) > 1 else "(root)",
            "title_guess": title_from_filename(str(rel)),
            "abstract": None,
            "source_method": None,
            "status": "needs_manual",
            "head_text": "",
        }

        abs_text, head = extract_with_pdftotext(pdf, raw_dir)
        if abs_text:
            rec.update(abstract=abs_text, source_method="pdftotext_layout", status="ok")
            counts["L1"] += 1
        else:
            rec["head_text"] = head[:3000] if isinstance(head, str) else ""
            abs2, head2 = extract_with_pdfplumber(pdf)
            if abs2:
                rec.update(abstract=abs2, source_method="pdfplumber", status="ok")
                counts["L2"] += 1
            else:
                if not rec["head_text"] and isinstance(head2, str):
                    rec["head_text"] = head2[:3000]
                pseudo = fallback_first_chunk(rec["head_text"])
                if pseudo:
                    rec.update(abstract=pseudo, source_method="first_chunk_pseudo",
                               status="ok_pseudo")
                    counts["L_pseudo"] += 1
                else:
                    counts["needs_manual"] += 1

        results.append(rec)
        if i % 20 == 0:
            print(f"  [{i}/{len(pdfs)}] {counts}", file=sys.stderr)

    out_file = data_dir / "abstracts.json"
    write_json(out_file, results)
    print(f"\nDone. Counts: {counts}", file=sys.stderr)
    print(f"Wrote {len(results)} records to {out_file}", file=sys.stderr)
    return {"counts": counts, "out_file": str(out_file)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    inp = Path(args.input).expanduser().resolve()
    out = resolve_output_dir(inp, args.output)
    run(inp, out)
