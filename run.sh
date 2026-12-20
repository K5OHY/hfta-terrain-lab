#!/usr/bin/env bash
# Starts HFTA Web on http://localhost:8502 (set PORT=... to change).
cd "$(dirname "$0")"
if [ -x .venv/Scripts/python.exe ]; then PY=.venv/Scripts/python.exe; else PY=.venv/bin/python; fi
exec "$PY" server.py
