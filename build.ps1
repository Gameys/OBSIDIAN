# OBSIDIAN build script: creates the venv, installs dependencies, runs tests and builds dist\OBSIDIAN.exe
# Usage (PowerShell):  .\build.ps1            full build
#                      .\build.ps1 -SkipTests skip the test suite
param([switch]$SkipTests)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating virtual environment (Python 3.12)..."
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Python 3.12 is required (winget install Python.Python.3.12)" }
}
$py = ".\.venv\Scripts\python.exe"

Write-Host "Installing dependencies..."
& $py -m pip install --upgrade pip -q
& $py -m pip install -r requirements.txt -q
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

Write-Host "Generating icon and sound assets..."
& $py tools\make_assets.py
if ($LASTEXITCODE -ne 0) { throw "asset generation failed" }

if (-not $SkipTests) {
    Write-Host "Running tests..."
    $env:QT_QPA_PLATFORM = "offscreen"
    & $py -m pytest -q -p no:cacheprovider
    if ($LASTEXITCODE -ne 0) { throw "tests failed" }
    Remove-Item Env:\QT_QPA_PLATFORM
}

Write-Host "Building OBSIDIAN.exe..."
& $py -m PyInstaller --noconfirm --clean OBSIDIAN.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$exe = Join-Path $PSScriptRoot "dist\OBSIDIAN.exe"
Write-Host "Signing the build..."
& $py tools\sign_update.py sign $exe
if ($LASTEXITCODE -ne 0) { throw "signing failed (first time? run: python tools\sign_update.py init)" }
Write-Host ""
Write-Host "Built: $exe  ($([math]::Round((Get-Item $exe).Length / 1MB, 1)) MB) + OBSIDIAN.exe.sig"
Write-Host "To ship it as an update, copy OBSIDIAN.exe AND OBSIDIAN.exe.sig into the 'new' folder next to the installed exe."
