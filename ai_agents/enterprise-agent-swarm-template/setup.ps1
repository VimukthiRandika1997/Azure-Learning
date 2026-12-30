# Setup script for Enterprise Agent Swarm Template (Windows PowerShell)
$ErrorActionPreference = 'Stop'

Write-Host "=== Setting up Enterprise Multi-Agent Swarm Template ===" -ForegroundColor Cyan

if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment in .venv..."
    python -m venv .venv
}

Write-Host "Activating virtual environment and installing dependencies..."
& .\.venv\Scripts\pip install --upgrade pip
& .\.venv\Scripts\pip install -r orchestrator/requirements.txt

if (-not (Test-Path ".env")) {
    Write-Host "Creating .env from .env.example..."
    Copy-Item .env.example .env
}

Write-Host "`nSetup complete! To run the local smoke test:" -ForegroundColor Green
Write-Host "  .\.venv\Scripts\python examples\test_local_workflow.py" -ForegroundColor Yellow
Write-Host "`nTo deploy to Azure:" -ForegroundColor Green
Write-Host "  azd auth login; az login; azd up" -ForegroundColor Yellow
