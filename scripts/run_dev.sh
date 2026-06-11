#!/usr/bin/env bash
# Dev runner: starts API on :8000 and Streamlit on :8501.
# Re-run safely; idempotent.
set -euo pipefail

cd "$(dirname "$0")/.."

if [ ! -d ".venv" ]; then
    python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -q --upgrade pip
pip install -q -r requirements.txt

if [ ! -f "data/seed_scenes/manifest.json" ]; then
    python scripts/seed_library.py
fi

uvicorn apps.api.main:app --reload --port 8000 &
API_PID=$!
trap "kill $API_PID 2>/dev/null || true" EXIT

streamlit run apps/web/streamlit_app.py
