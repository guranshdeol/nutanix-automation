# Self-bootstrapping launcher: ensures .venv + deps, then starts the wizard
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path '.\.venv\Scripts\python.exe')) {
    Write-Host '[*] First run: setting up virtual environment...'
    & "$PSScriptRoot\setup_venv.ps1"
}
& '.\.venv\Scripts\python.exe' nutanix_wizard.py @args
