# Create .venv and install dependencies (Windows PowerShell)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
# Prefer the real Python installs; fall back to py/python shims.
$pyExe = $null
$candidates = @(
    "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
    "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe"
)
foreach ($c in $candidates) { if ((Test-Path $c) -and (-not $pyExe)) { $pyExe = $c } }
if (-not $pyExe) {
    if (Get-Command py -ErrorAction SilentlyContinue) { $pyExe = 'py -3' }
    elseif (Get-Command python -ErrorAction SilentlyContinue) { $pyExe = 'python' }
    else { throw 'No Python found. Install Python 3.10+ from https://www.python.org/downloads/' }
}
if (-not (Test-Path '.\.venv\Scripts\python.exe')) {
    Write-Host "[*] Creating virtual environment with $pyExe ..."
    if ($pyExe -eq 'py -3') { & py -3 -m venv .venv }
    elseif ($pyExe -eq 'python') { & python -m venv .venv }
    else { & $pyExe -m venv .venv }
} else {
    Write-Host '[*] .venv already exists - refreshing dependencies...'
}
& '.\.venv\Scripts\python.exe' -m pip install --upgrade pip
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.txt
Write-Host ''
Write-Host '[OK] Done. Start the tool with:  .\run.ps1'
