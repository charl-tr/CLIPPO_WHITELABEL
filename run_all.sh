#!/bin/bash

# Unified launcher: activates conda env, starts FastAPI backend + Studio UI.
set -euo pipefail

PROJECT_ROOT="/Users/charlesterrier/yt/OLD/CLIPPO_WHITELABEL"
CONDA_ENV="${1:-gavebot}"

if ! command -v conda >/dev/null 2>&1; then
  echo "❌ conda introuvable. Installe Anaconda/Miniconda puis réessaie."
  exit 1
fi

source "$(conda info --base)/etc/profile.d/conda.sh"
conda activate "${CONDA_ENV}"

cd "${PROJECT_ROOT}"

cleanup() {
  if [[ -n "${UVICORN_PID:-}" ]]; then
    kill "${UVICORN_PID}" 2>/dev/null || true
  fi
  if [[ -n "${STUDIO_PID:-}" ]]; then
    kill "${STUDIO_PID}" 2>/dev/null || true
  fi
}
trap cleanup EXIT

echo "🚀 Environnement '${CONDA_ENV}' actif. Lancement du backend..."
uvicorn main:app --reload --host 127.0.0.1 --port 8000 &
UVICORN_PID=$!

sleep 2

echo "🌐 Lancement de l'interface Studio sur http://127.0.0.1:3000/studio.html"
python3 serve_studio.py &
STUDIO_PID=$!

echo ""
echo "✅ Backend:    http://127.0.0.1:8000"
echo "✅ Studio UI:  http://127.0.0.1:3000/studio.html"
echo ""
echo "⏹️  Ctrl+C pour tout arrêter."

wait

