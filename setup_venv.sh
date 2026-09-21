#!/usr/bin/env bash
# Create .venv and install dependencies (Linux/macOS)
set -euo pipefail
cd "$(dirname "$0")"
# Prefer a versioned python3; fall back to plain python3.
PYEXE=""
for c in python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1; then PYEXE="$c"; break; fi
done
if [ -z "$PYEXE" ]; then
  echo "[!] No python3 found. Install Python 3.10+ from https://www.python.org/downloads/"
  exit 1
fi
if [ ! -x ".venv/bin/python" ]; then
  echo "[*] Creating virtual environment with $PYEXE ..."
  "$PYEXE" -m venv .venv
else
  echo "[*] .venv already exists - refreshing dependencies..."
fi
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
echo ""
echo "[OK] Done. Start the tool with:  ./run.sh"
