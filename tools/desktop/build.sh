#!/usr/bin/env bash
# Pack HF Terrain Lab into a folder that runs without installing anything: dist/HF-Terrain-Lab.
# Run setup.sh first (with HFTA_PORTABLE=1), on the kind of computer the copy is for.
set -euo pipefail
cd "$(dirname "$0")/../.."
PY=.venv/bin/python SEP=:
[ -x .venv/Scripts/python.exe ] && PY=.venv/Scripts/python.exe SEP=";"
"$PY" -m pip install -q pyinstaller
ADD=()
for f in openhfta/*.so openhfta/*.dll openhfta/*.dylib; do [ -f "$f" ] && ADD+=(--add-binary "$f${SEP}openhfta"); done
"$PY" -m PyInstaller --noconfirm --clean --console --name HF-Terrain-Lab "${ADD[@]}" \
  --add-data "static${SEP}static" --add-data "terrain_lab/data${SEP}terrain_lab/data" \
  --collect-submodules terrain_lab --collect-submodules uvicorn --collect-all rasterio desktop.py
cp LICENSE THIRD_PARTY_NOTICES.md dist/HF-Terrain-Lab/
cp openhfta/LICENSE dist/HF-Terrain-Lab/OpenHFTA-LICENSE
