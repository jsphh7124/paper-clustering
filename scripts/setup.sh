#!/usr/bin/env bash
# setup.sh — macOS / Linux installer for paper-clustering plugin.
#
# Usage:
#   bash setup.sh                # full install (creates venv, installs deps)
#   bash setup.sh --check-only   # only check prerequisites, no install

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_DIR="$(dirname "$SCRIPT_DIR")"
VENV_DIR="$HOME/.cache/paper-clustering/venv"
REQ_FILE="$PLUGIN_DIR/requirements.txt"
CHECK_ONLY=0

for arg in "$@"; do
    case "$arg" in
        --check-only) CHECK_ONLY=1 ;;
        --force) FORCE=1 ;;
    esac
done

echo "=== paper-clustering setup ==="
echo "Plugin dir: $PLUGIN_DIR"
echo "Venv dir:   $VENV_DIR"
echo

# 1. Python check
if ! command -v python3 >/dev/null 2>&1; then
    echo "ERROR: python3 not found. Install Python 3.9+ first." >&2
    exit 1
fi
PY_VERSION="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
PY_MAJOR_MINOR_NUM="$(python3 -c 'import sys; print(sys.version_info.major * 100 + sys.version_info.minor)')"
if [ "$PY_MAJOR_MINOR_NUM" -lt 309 ]; then
    echo "ERROR: Python 3.9+ required, found $PY_VERSION" >&2
    exit 1
fi
echo "[OK] Python $PY_VERSION"

# 2. pdftotext check
if ! command -v pdftotext >/dev/null 2>&1; then
    echo "[WARN] pdftotext not found."
    echo "       On macOS:  brew install poppler"
    echo "       On Linux:  apt install poppler-utils  (or equivalent)"
    if [ "$CHECK_ONLY" -eq 0 ]; then
        echo "ERROR: pdftotext is required for abstract extraction." >&2
        exit 1
    fi
else
    echo "[OK] pdftotext: $(command -v pdftotext)"
fi

# Check-only mode: report venv status and exit
if [ "$CHECK_ONLY" -eq 1 ]; then
    if [ -d "$VENV_DIR" ] && [ -x "$VENV_DIR/bin/python" ]; then
        echo "[OK] venv exists at $VENV_DIR"
        # Check critical packages
        if "$VENV_DIR/bin/python" -c "import sentence_transformers, networkx, leidenalg, umap, plotly" >/dev/null 2>&1; then
            echo "[OK] All critical packages importable"
            exit 0
        else
            echo "[WARN] venv exists but some packages missing. Re-run setup.sh"
            exit 1
        fi
    else
        echo "[MISSING] venv not found. Run: bash $SCRIPT_DIR/setup.sh"
        exit 1
    fi
fi

# 3. Create venv
mkdir -p "$(dirname "$VENV_DIR")"
if [ ! -d "$VENV_DIR" ]; then
    echo "Creating venv at $VENV_DIR ..."
    python3 -m venv "$VENV_DIR"
fi

# 4. Install deps
echo "Upgrading pip..."
"$VENV_DIR/bin/pip" install --upgrade pip --quiet

echo "Installing requirements (first install ~600MB; takes 5-15 min)..."
"$VENV_DIR/bin/pip" install -r "$REQ_FILE"

# 5. Verify
echo
echo "Verifying installation..."
"$VENV_DIR/bin/python" -c "
import sentence_transformers, transformers, networkx, igraph, leidenalg, umap, sklearn, pdfplumber, plotly
print('[OK] All packages importable')
print(f'  sentence-transformers {sentence_transformers.__version__}')
print(f'  transformers {transformers.__version__}')
print(f'  networkx {networkx.__version__}')
print(f'  leidenalg {leidenalg.version}')
print(f'  umap-learn {umap.__version__}')
"

echo
echo "=== Setup complete ==="
echo "venv: $VENV_DIR"
echo
echo "Usage from Claude Code:"
echo "  /cluster-papers <pdf-folder>"
echo
echo "First run will additionally download SPECTER2 (~440MB) on demand."
