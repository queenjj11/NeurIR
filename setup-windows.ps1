$ErrorActionPreference = "Stop"
$Backend = Join-Path $PSScriptRoot "backend"
$Frontend = Join-Path $PSScriptRoot "frontend"
Write-Host "NeurIR setup: lightweight backend; no PyTorch download required" -ForegroundColor Cyan
Set-Location $Backend
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    python -m venv .venv
}
$Py = Join-Path $Backend ".venv\Scripts\python.exe"
& $Py -m pip install --upgrade pip
& $Py -m pip install -r requirements.txt
Write-Host "Backend dependencies installed. Start backend with:" -ForegroundColor Green
Write-Host "  cd `"$Backend`"; .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000"
Write-Host "In another terminal, run npm install and npm run dev from: $Frontend" -ForegroundColor Yellow
