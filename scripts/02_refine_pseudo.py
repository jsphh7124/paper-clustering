"""
Stage 2: Refine pseudo abstracts using INTRODUCTION-boundary heuristic.

Many older journals print abstract without an explicit "Abstract" label,
directly under authors and before INTRODUCTION. Find the last substantial
prose block before INTRODUCTION/I. INTRODUCTION/1. INTRODUCTION.

Updates abstracts.json in place: changes status from ok_pseudo to ok_refined
when a better abstract is found.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent))
from _common import (  # noqa: E402
    resolve_output_dir, get_data_dir, get_raw_text_dir,
    read_json, write_json,
)

NOISE_PATTERNS = [
    r"DOI:\s*\S+",
    r"doi:\s*\S+",
    r"https?://\S+",
    r"\b\d{4}-\d{4}\b",
    r"©\s*\d{4}.*?(?:Press|Ltd|Inc|Publisher|Wiley|Elsevier|Sage|Springer|Taylor)",
    r"All rights reserved\.?",
    r"Address for correspondence.*",
    r"E-?mail:\s*\S+",
    r"Published by.*",
]


def clean_block(text: str) -> str:
    out = text
    for pat in NOISE_PATTERNS:
        out = re.sub(pat, "", out, flags=re.IGNORECASE)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def find_intro_position(text: str) -> Optional[int]:
    patterns = [
        r"\n\s*INTRODUCTION\s*\n",
        r"\n\s*Introduction\s*\n",
        r"\n\s*1\.?\s+INTRODUCTION\s*\n",
        r"\n\s*1\.?\s+Introduction\s*\n",
        r"\n\s*I\.\s+INTRODUCTION\s*\n",
        r"\n\s*1\s+INTRODUCTION\b",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.start()
    return None


def extract_abstract_block(raw_text: str) -> Optional[str]:
    if not raw_text:
        return None

    search_text = raw_text[:8000]
    intro_pos = find_intro_position(search_text)
    before_intro = search_text[:intro_pos] if intro_pos else search_text[:5000]

    # Strategy A: explicit Abstract label
    m = re.search(
        r"(?is)\babstract\b[\s:.\n]{0,5}(.+?)(?=\n\s*(?:keywords?|key\s*words|introduction|background|1\.\s)\b)",
        before_intro,
    )
    if m:
        cand = clean_block(m.group(1))
        if 100 <= len(cand) <= 4000:
            return cand

    # Strategy B: 摘要
    m = re.search(r"(?is)摘\s*要[\s:.\n]{0,5}(.+?)(?=\n\s*(?:關鍵|key))", before_intro)
    if m:
        cand = clean_block(m.group(1))
        if 100 <= len(cand) <= 4000:
            return cand

    # Strategy C: longest prose paragraph before intro
    paragraphs = re.split(r"\n\s*\n+", before_intro)
    candidates = []
    for p in paragraphs:
        p_clean = clean_block(p)
        if len(p_clean) < 150 or len(p_clean) > 4000:
            continue
        signal_words = re.findall(
            r"\b(?:study|research|results?|findings?|examined?|investigated?|"
            r"hypothes\w+|participants?|effect\w*|model|relationship|impact|"
            r"propose\w*|present\w*|review|analy\w+|data|sample)\b",
            p_clean, re.IGNORECASE,
        )
        digit_ratio = sum(c.isdigit() for c in p_clean) / max(len(p_clean), 1)
        if digit_ratio > 0.15:
            continue
        words = p_clean.split()
        if len(words) < 30:
            continue
        upper_ratio = sum(1 for w in words if w.isupper() and len(w) > 2) / len(words)
        if upper_ratio > 0.30:
            continue
        score = len(signal_words) * 10 + min(len(p_clean), 1500) / 100
        candidates.append((score, p_clean))

    if candidates:
        candidates.sort(reverse=True)
        return candidates[0][1]

    return None


def run(input_folder: Path, output_dir: Path) -> dict:
    data_dir = get_data_dir(output_dir)
    raw_dir = get_raw_text_dir(output_dir)
    abs_file = data_dir / "abstracts.json"
    if not abs_file.exists():
        raise SystemExit("ERROR: abstracts.json not found. Run stage 01 first.")

    data = read_json(abs_file)
    refined = 0
    still_pseudo = 0

    for rec in data:
        if rec["status"] != "ok_pseudo":
            continue
        stem = Path(rec["file"]).stem
        raw_file = raw_dir / (stem + ".txt")
        if not raw_file.exists():
            still_pseudo += 1
            continue
        raw_text = raw_file.read_text(errors="ignore")
        new_abs = extract_abstract_block(raw_text)
        if new_abs and len(new_abs) >= 150 and new_abs != rec["abstract"]:
            rec["abstract"] = new_abs
            rec["source_method"] = "intro_boundary_heuristic"
            rec["status"] = "ok_refined"
            refined += 1
        else:
            still_pseudo += 1

    write_json(abs_file, data)
    print(f"Refined: {refined}", file=sys.stderr)
    print(f"Still pseudo: {still_pseudo}", file=sys.stderr)
    print(f"Total: {len(data)}", file=sys.stderr)
    return {"refined": refined, "still_pseudo": still_pseudo}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    inp = Path(args.input).expanduser().resolve()
    out = resolve_output_dir(inp, args.output)
    run(inp, out)
