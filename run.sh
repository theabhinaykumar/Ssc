#!/bin/sh
set -eu
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
if [ ! -f .venv/dependencies-ready ]; then
    .venv/bin/python -m pip install -r requirements.txt
    touch .venv/dependencies-ready
fi
exec .venv/bin/python app.py
