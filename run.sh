#!/usr/bin/env bash
# Self-bootstrapping launcher: ensures .venv + deps, then starts the wizard
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x ".venv/bin/python" ]; then
  echo "[*] First run: setting up virtual environment..."
  bash "$(dirname "$0")/setup_venv.sh"
fi
exec .venv/bin/python nutanix_wizard.py "$@"
