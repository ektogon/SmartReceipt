# Start the FastAPI backend and the Streamlit frontend in two windows.
# Run from the repository root:
#   .\scripts\run_local.ps1
#
# The script uses the local virtual environment and the mock OCR backend by
# default so the UI works without downloading PaddleOCR. Remove the
# OCR_BACKEND line after installing requirements-ml.txt to use real OCR.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    throw "Virtual environment not found. Run: uv venv --python 3.12 .venv; uv pip install -r requirements-dev.txt"
}

$env:PYTHONIOENCODING = "utf-8"
$env:OCR_BACKEND = "mock"
$env:CATEGORIZER_BACKEND = "keyword"
$env:DATABASE_URL = "sqlite:///./data/smartreceipt.db"
$env:SMARTRECEIPT_API_URL = "http://localhost:8000"

Start-Process -FilePath ".venv\Scripts\python.exe" `
    -ArgumentList "-m", "uvicorn", "api.main:app", "--reload", "--port", "8000" `
    -WorkingDirectory $root

Start-Sleep -Seconds 3

Start-Process -FilePath ".venv\Scripts\python.exe" `
    -ArgumentList "-m", "streamlit", "run", "app/streamlit_app.py" `
    -WorkingDirectory $root

Write-Host "API:       http://localhost:8000/docs"
Write-Host "Streamlit: http://localhost:8501"
Write-Host "Press Ctrl+C in each window to stop."
