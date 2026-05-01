# Quick launch script for Windows.
# Usage:  .\run.ps1
# First time: copy .env.example to .env and put your OPENAI_API_KEY in.

if (-not (Test-Path .venv)) {
    Write-Host "Creating virtualenv..."
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install --upgrade pip
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
}

if (-not (Test-Path .env)) {
    Write-Host "No .env yet -- copy .env.example to .env and add OPENAI_API_KEY first."
}

.\.venv\Scripts\python.exe -m streamlit run app.py
