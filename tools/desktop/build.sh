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
echo "${HFTA_VERSION:-}" > terrain_lab/data/version.txt          # so a published copy can tell when a newer one is out
"$PY" -m PyInstaller --noconfirm --clean --console --name HF-Terrain-Lab "${ADD[@]}" \
  --add-data "static${SEP}static" --add-data "terrain_lab/data${SEP}terrain_lab/data" \
  --collect-submodules terrain_lab --collect-submodules uvicorn --collect-all rasterio \
  --collect-submodules attr --collect-submodules attrs desktop.py      # rasterio needs attrs, which loads its parts by name since 26.2
cp LICENSE THIRD_PARTY_NOTICES.md dist/HF-Terrain-Lab/
cp openhfta/LICENSE dist/HF-Terrain-Lab/OpenHFTA-LICENSE
# the license texts of everything packed in
"$PY" - dist/HF-Terrain-Lab/licenses <<'PYEOF'
import importlib.metadata as md, pathlib, shutil, sys, sysconfig
out = pathlib.Path(sys.argv[1])
for d in md.distributions():
    for f in d.files or []:
        if ".dist-info" in str(f) and any(w in f.name.upper() for w in ("LICEN", "COPYING", "NOTICE")) and f.locate().is_file():
            to = out / d.metadata["Name"] / f.name
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(f.locate(), to)
for p in (pathlib.Path(sysconfig.get_path("stdlib")) / "LICENSE.txt", pathlib.Path(sys.base_prefix) / "LICENSE.txt"):
    if p.is_file():
        (out / "Python").mkdir(parents=True, exist_ok=True)
        shutil.copy(p, out / "Python" / "LICENSE.txt")
PYEOF
cp -R tools/desktop/licenses/GEOS dist/HF-Terrain-Lab/licenses/
