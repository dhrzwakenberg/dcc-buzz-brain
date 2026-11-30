#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
if [ ! -x .venv/bin/python ]; then
    "${BUZZ_PYTHON:-python3}" -m venv .venv
fi
exec .venv/bin/python -m buzz_brain.server --port "${1:-8765}"
