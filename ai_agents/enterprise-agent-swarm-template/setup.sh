#!/usr/bin/env bash
# Setup script for Enterprise Agent Swarm Template (Linux/macOS)
set -euo pipefail

echo "=== Setting up Enterprise Multi-Agent Swarm Template ==="

if [ ! -d ".venv" ]; then
    echo "Creating virtual environment in .venv..."
    python3 -m venv .venv
fi

echo "Activating virtual environment and installing dependencies..."
source .venv/bin/activate
pip install --upgrade pip
pip install -r orchestrator/requirements.txt

if [ ! -f ".env" ]; then
    echo "Creating .env from .env.example..."
    cp .env.example .env
fi

echo ""
echo "Setup complete! To run the local smoke test:"
echo "  source .venv/bin/activate && python examples/test_local_workflow.py"
echo ""
echo "To deploy to Azure:"
echo "  azd auth login && az login && azd up"
