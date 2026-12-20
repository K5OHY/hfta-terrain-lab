#!/usr/bin/env bash
cd "$(dirname "$0")"
VENV_BIN=.venv/bin
[ -d .venv/Scripts ] && VENV_BIN=.venv/Scripts  # Windows
exec "$VENV_BIN/python" -m streamlit run app.py "$@"
