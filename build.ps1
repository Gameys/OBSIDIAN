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

$version = (& $py -c "import obsidian; print(obsidian.__version__)").Trim()
$out = Join-Path $PSScriptRoot "dist\out"          # separate from any copy you're running
Write-Host "Building OBSIDIAN.exe $version..."
& $py -m PyInstaller --noconfirm --clean --distpath $out OBSIDIAN.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$exe = Join-Path $out "OBSIDIAN.exe"
Write-Host "Signing the build..."
& $py tools\sign_update.py sign $exe
if ($LASTEXITCODE -ne 0) { throw "signing failed (first time? run: python tools\sign_update.py init)" }

# ---- downloadable release: installer + portable exe + checksums -----------------------------
$release = Join-Path $PSScriptRoot "dist\release"
New-Item -ItemType Directory -Force $release | Out-Null
Get-ChildItem $release -File | Remove-Item -Force
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
    Write-Host "Building the installer..."
    & $iscc /Q "/DMyAppVersion=$version" "/DSourceDir=$out" installer\OBSIDIAN.iss
    if ($LASTEXITCODE -ne 0) { throw "installer build failed" }
} else {
    Write-Warning "Inno Setup not found (winget install JRSoftware.InnoSetup) - skipping the installer."
}
Copy-Item LICENSE (Join-Path $release "LICENSE.txt")
Copy-Item THIRD-PARTY-NOTICES.txt $release
Copy-Item $exe (Join-Path $release "OBSIDIAN-$version-portable.exe")
Copy-Item "$exe.sig" (Join-Path $release "OBSIDIAN-$version-portable.exe.sig")
Get-ChildItem $release -File -Filter *.exe | ForEach-Object {
    "{0}  {1}" -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.Name
} | Set-Content -Encoding ascii (Join-Path $release "SHA256SUMS.txt")

Write-Host ""
Write-Host "Release $version ready in $release :"
Get-ChildItem $release -File | ForEach-Object { "  {0,-40} {1,8:N1} MB" -f $_.Name, ($_.Length / 1MB) }
Write-Host "To ship it as an in-app update, copy dist\out\OBSIDIAN.exe AND OBSIDIAN.exe.sig into the 'new' folder next to the installed exe."
