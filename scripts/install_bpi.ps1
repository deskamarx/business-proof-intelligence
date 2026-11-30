param([switch]$Force)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $root
Write-Host "Business Proof Intelligence - installer"
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating virtual environment..."
    python -m venv .venv
}
Write-Host "Installing Python dependencies..."
& .venv\Scripts\python.exe -m pip install --upgrade pip
& .venv\Scripts\python.exe -m pip install -r requirements.lock.txt
Write-Host "Verifying engines..."
$env:PYTHONPATH = "$root\backend"
$env:PYTHONIOENCODING = "utf-8"
& .venv\Scripts\python.exe -c "from app.ocr.registry import available_engines; import pprint; pprint.pprint(available_engines())"
Write-Host "Installation complete. Run scripts\start_bpi.bat"