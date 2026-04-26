"""
Stage 3: Generate SPECTER2 embeddings.

Input:  <output>/data/abstracts.json
Output: <output>/data/embeddings.npy   (N x 768 float32 array)
        <output>/data/embeddings_files.json   (N filenames in same order)

Uses allenai/specter2_base + allenai/specter2 adapter (proximity adapter).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List

sys.path.insert(0, str(Path(__file__).parent))
from _common import (  # noqa: E402
    resolve_output_dir, get_data_dir, read_json, write_json,
)

MODEL = "allenai/specter2_base"
ADAPTER = "allenai/specter2"


def load_specter2():
    import torch  # noqa: F401  (used implicitly)
    from transformers import AutoTokenizer
    from adapters import AutoAdapterModel
    print("Loading SPECTER2 (allenai/specter2_base + adapter)...", file=sys.stderr)
    tokenizer = AutoTokenizer.from_pretrained(MODEL)
    model = AutoAdapterModel.from_pretrained(MODEL)
    model.load_adapter(ADAPTER, source="hf", load_as="specter2", set_active=True)
    model.train(False)
    return tokenizer, model


def encode(tokenizer, model, texts: List[str], batch_size: int = 8):
    import numpy as np
    import torch
    out = []
    with torch.no_grad():
        for i in range(0, len(texts), batch_size):
            batch = texts[i:i + batch_size]
            enc = tokenizer(
                batch, padding=True, truncation=True,
                return_tensors="pt", max_length=512,
            )
            res = model(**enc)
            emb = res.last_hidden_state[:, 0, :]
            out.append(emb.cpu().numpy().astype("float32"))
            if (i // batch_size) % 5 == 0:
                print(f"  encoded {min(i + batch_size, len(texts))}/{len(texts)}",
                      file=sys.stderr)
    return np.concatenate(out, axis=0)


def run(input_folder: Path, output_dir: Path) -> dict:
    import numpy as np
    data_dir = get_data_dir(output_dir)
    abs_file = data_dir / "abstracts.json"
    if not abs_file.exists():
        raise SystemExit("ERROR: abstracts.json not found. Run stage 01 first.")

    data = read_json(abs_file)
    print(f"Loaded {len(data)} records", file=sys.stderr)

    tokenizer, model = load_specter2()
    sep = tokenizer.sep_token

    texts = []
    files = []
    for r in data:
        title = (r.get("title_guess") or "").strip()
        abstract = (r.get("abstract") or "").strip()
        texts.append(f"{title}{sep}{abstract}")
        files.append(r["file"])

    print(f"Encoding {len(texts)} papers...", file=sys.stderr)
    X = encode(tokenizer, model, texts, batch_size=8)
    print(f"Embeddings shape: {X.shape}", file=sys.stderr)

    npy_file = data_dir / "embeddings.npy"
    files_file = data_dir / "embeddings_files.json"
    np.save(npy_file, X)
    write_json(files_file, files)
    print(f"Saved -> {npy_file}, {files_file}", file=sys.stderr)
    return {"shape": list(X.shape), "out_file": str(npy_file)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    inp = Path(args.input).expanduser().resolve()
    out = resolve_output_dir(inp, args.output)
    run(inp, out)
