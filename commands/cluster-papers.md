---
description: Cluster a folder of academic PDFs using SPECTER2 + Leiden + UMAP, with optional ground-truth validation
argument-hint: <pdf-folder> [--db <path>] [--cross-refs <path>] [--cross-symbol <sym>] [--output <path>]
allowed-tools: Bash, Read, Write, Edit, Agent
---

# /cluster-papers — Topic Clustering for a PDF Folder

Run SPECTER2 + Leiden clustering pipeline on `$1` (PDF folder). Produces
topic map, bridge papers, UMAP visualization, and markdown report.

## Arguments

- `$1` — PDF folder (required)
- `--db <path>` — SQLite ground-truth db (optional; auto-detected if omitted)
- `--cross-refs <path>` — Markdown cross-reference file (optional; auto-detected)
- `--cross-symbol <sym>` — Symbol marking cross-category papers (default: `⤷`)
- `--output <path>` — Output directory (default: `<pdf-folder>/../<folder-name>_clustering/`)

## Pipeline Orchestration

You (Anita) orchestrate the pipeline. The Python pipeline runs in stages and
pauses for LLM-dependent steps (paper-type tagging, cluster naming). For those
stages, dispatch a Haiku subagent to keep token cost low.

### Stage 1: Setup check

Run:
```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/setup.sh" --check-only
```

If venv is missing, prompt the user:
> "First-time setup needed (~600MB download for PyTorch + SPECTER2). Run
> `bash ${CLAUDE_PLUGIN_ROOT}/scripts/setup.sh` first. Continue?"

### Stage 2: Run extract + embed (Python only, no LLM)

```bash
"$HOME/.cache/paper-clustering/venv/bin/python" \
  "${CLAUDE_PLUGIN_ROOT}/scripts/pipeline.py" \
  --input "$1" \
  --stage extract_embed \
  [other args from $ARGUMENTS]
```

This runs: extract abstracts (with 6-layer fallback), refine pseudo abstracts,
embed via SPECTER2, optionally map to SQLite ground truth.

### Stage 3: Paper-type tagging (LLM via Haiku subagent)

Dispatch a Haiku subagent to read the abstracts.json (path printed by pipeline)
and write paper_types.json. Pass the prompt:

```
Read <abstracts.json path>. For each paper, determine paper_type from
{empirical, meta_analysis, review, theory, chapter, methodology}. Output to
<paper_types.json path>. Format: [{file, paper_type, reason}, ...].
Default to "empirical" if abstract is too truncated.
```

### Stage 4: Cluster + analyze (Python only)

```bash
"$HOME/.cache/paper-clustering/venv/bin/python" \
  "${CLAUDE_PLUGIN_ROOT}/scripts/pipeline.py" \
  --input "$1" \
  --stage cluster \
  [other args]
```

Runs Leiden clustering at multiple resolutions, picks best by NMI (if GT
available) else by modularity, computes betweenness, runs UMAP, optionally
parses cross-reference markers.

### Stage 5: Cluster naming (LLM via Haiku subagent)

Dispatch a Haiku subagent to read clustering_result.json + abstracts.json and
write cluster_labels.json. Pass:

```
Read <clustering_result.json> and <abstracts.json>. For each cluster in BOTH
"all" and "empirical_only" versions, write a 4-10 word descriptive label
based on top-3 ground-truth topic + sample of 5 member papers' titles.
Output: cluster_labels.json with same structure.
IMPORTANT: Avoid using the same label for two clusters in the same version.
If two clusters genuinely cover the same dominant topic, distinguish by
sub-theme (e.g., "Cybervetting concepts" vs "Cybervetting platforms").
```

### Stage 6: Render outputs (Python only)

```bash
"$HOME/.cache/paper-clustering/venv/bin/python" \
  "${CLAUDE_PLUGIN_ROOT}/scripts/pipeline.py" \
  --input "$1" \
  --stage render \
  [other args]
```

Generates HTML visualizations, CSVs, and final markdown report.

### Stage 7: Report to user

Print a summary:
- N papers processed, N clusters found
- NMI / ARI vs ground truth (if available)
- Top 5 bridge papers
- File paths to report.md, HTML files, CSVs
- Voice notification if appropriate (`bash $HOME/.claude/scripts/say.sh "聚類分析跑完了"`)

## Notes

- Total runtime: 30-60 min depending on folder size (mostly SPECTER2 encoding).
- All intermediate JSON files go to `<output>/data/` for re-runs.
- If user wants to re-run with different args, intermediate files are reused
  unless `--force` is passed.
- Voice notify on completion (OMC convention).
