#!/usr/bin/env bash
set -euo pipefail

export STORAGE_ROOT="${STORAGE_ROOT:-./local-storage}"
export FLASK_APP=app.py

mkdir -p "$STORAGE_ROOT"
flask run --host 0.0.0.0 --port "${PORT:-8000}"
