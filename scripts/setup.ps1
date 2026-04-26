# setup.ps1 - Windows installer for paper-clustering plugin.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File setup.ps1
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -CheckOnly

param(
    [switch]$CheckOnly,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PluginDir = Split-Path -Parent $ScriptDir
$VenvDir = "$env:LOCALAPPDATA\paper-clustering\venv"
$ReqFile = "$PluginDir\requirements.txt"

Write-Host "=== paper-clustering setup (Windows) ==="
Write-Host "Plugin dir: $PluginDir"
Write-Host "Venv dir:   $VenvDir"
Write-Host

# 1. Python check
$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    $python = Get-Command python3 -ErrorAction SilentlyContinue
}
if (-not $python) {
    Write-Error "Python not found. Install Python 3.9+ from https://python.org"
    exit 1
}
$pyVersion = & $python.Path -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")'
$pyVersionNum = & $python.Path -c 'import sys; print(sys.version_info.major * 100 + sys.version_info.minor)'
if ([int]$pyVersionNum -lt 309) {
    Write-Error "Python 3.9+ required, found $pyVersion"
    exit 1
}
Write-Host "[OK] Python $pyVersion"

# 2. pdftotext check
$pdftotext = Get-Command pdftotext -ErrorAction SilentlyContinue
if (-not $pdftotext) {
    Write-Host "[WARN] pdftotext not found." -ForegroundColor Yellow
    Write-Host "       Install poppler:"
    Write-Host "         choco install poppler          (Chocolatey)"
    Write-Host "         scoop install poppler          (Scoop)"
    if (-not $CheckOnly) {
        Write-Error "pdftotext is required for abstract extraction."
        exit 1
    }
} else {
    Write-Host "[OK] pdftotext: $($pdftotext.Path)"
}

# Check-only mode
if ($CheckOnly) {
    if ((Test-Path "$VenvDir\Scripts\python.exe")) {
        Write-Host "[OK] venv exists at $VenvDir"
        $check = & "$VenvDir\Scripts\python.exe" -c "import sentence_transformers, networkx, leidenalg, umap, plotly" 2>&1
        if ($LASTEXITCODE -eq 0) {
            Write-Host "[OK] All critical packages importable"
            exit 0
        } else {
            Write-Host "[WARN] venv exists but some packages missing. Re-run setup.ps1" -ForegroundColor Yellow
            exit 1
        }
    } else {
        Write-Host "[MISSING] venv not found. Run setup.ps1" -ForegroundColor Yellow
        exit 1
    }
}

# 3. Create venv
$VenvParent = Split-Path -Parent $VenvDir
if (-not (Test-Path $VenvParent)) {
    New-Item -ItemType Directory -Path $VenvParent -Force | Out-Null
}
if (-not (Test-Path $VenvDir)) {
    Write-Host "Creating venv at $VenvDir ..."
    & $python.Path -m venv $VenvDir
}

# 4. Install deps
Write-Host "Upgrading pip..."
& "$VenvDir\Scripts\pip.exe" install --upgrade pip --quiet

Write-Host "Installing requirements (first install ~600MB; takes 5-15 min)..."
& "$VenvDir\Scripts\pip.exe" install -r $ReqFile

# 5. Verify
Write-Host
Write-Host "Verifying installation..."
& "$VenvDir\Scripts\python.exe" -c @"
import sentence_transformers, transformers, networkx, igraph, leidenalg, umap, sklearn, pdfplumber, plotly
print('[OK] All packages importable')
print(f'  sentence-transformers {sentence_transformers.__version__}')
print(f'  transformers {transformers.__version__}')
print(f'  networkx {networkx.__version__}')
print(f'  leidenalg {leidenalg.version}')
print(f'  umap-learn {umap.__version__}')
"@

Write-Host
Write-Host "=== Setup complete ==="
Write-Host "venv: $VenvDir"
Write-Host
Write-Host "Usage from Claude Code:"
Write-Host "  /cluster-papers <pdf-folder>"
Write-Host
Write-Host "First run will additionally download SPECTER2 (~440MB) on demand."
