#!/usr/bin/env bash
# Create the Python 3.11 venv and install the EXACT locked environment.
# Run once from the repo root:  bash scripts/setup_venv.sh
# (Windows Git Bash and Linux both work; adjust PY311 if 3.11 isn't the default.)
set -euo pipefail
cd "$(dirname "$0")/.."

PY311="${PY311:-python3.11}"
command -v "$PY311" >/dev/null 2>&1 || PY311=python
"$PY311" --version  # must print 3.11.x

"$PY311" -m venv .venv
.venv/bin/python -m pip install --upgrade pip
# The lock file is the reproduction contract (see REPRODUCTION_NOTES.md H4).
.venv/bin/python -m pip install -r requirements.lock.txt

echo "OK: .venv ready with $(.venv/bin/python -m pip list 2>/dev/null | wc -l) packages"
echo "Run the doctor:  .venv/bin/python scripts/doctor.py"
