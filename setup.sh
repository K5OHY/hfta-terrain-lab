#!/usr/bin/env bash
# One-time setup: fetch and build the OpenHFTA engine, install Python packages.
# Needs git, python3 and gfortran (macOS: `brew install gcc`; Debian/Ubuntu:
# `sudo apt install gfortran python3-venv`; Windows: WinLibs via
# `winget install BrechtSanders.WinLibs.POSIX.UCRT`, then run this in Git Bash).
set -euo pipefail
cd "$(dirname "$0")"

# (the odd ${EXTRA[@]+...} below is for the old bash that Macs come with, which stops on an empty list)
MAKE=make PY=python3 VENV_BIN=.venv/bin EXTRA=()
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*)
    command -v make >/dev/null || MAKE=mingw32-make
    PY=python VENV_BIN=.venv/Scripts
    # Link the Fortran runtime in, so Python can load the DLL without
    # needing the compiler's bin folder on its DLL search path.
    EXTRA=(NATIVE_LDFLAGS="-shared -static")
    export HFTA_LDFLAGS="-static" PYTHON=python
    ;;
esac

[ -d openhfta ] || git clone --depth 1 https://github.com/RioDXGroup/openhfta

if [ "$(uname -m)" = "x86_64" ]; then
  "$MAKE" -C openhfta ${EXTRA[@]+"${EXTRA[@]}"}
else
  # The upstream flags force the x87 FPU to match legacy HFTA bit for bit.
  # That FPU only exists on Intel/AMD, so on ARM (Apple Silicon) we build
  # without it. Results should be very close but may differ slightly from HFTA.
  echo "Note: non-x86 CPU ($(uname -m)); building without x87 HFTA-matching flags."
  "$MAKE" -C openhfta ${EXTRA[@]+"${EXTRA[@]}"} FFLAGS_COMMON="-O0 -ffast-math -fno-associative-math -fno-reciprocal-math -ffree-line-length-none"
fi

[ -d .venv ] || "$PY" -m venv .venv
"$VENV_BIN/python" -m pip install -q -r requirements.txt

# "Analyze an area": the quick engines and the map reader.
# If any of this fails the rest of the app still works, without that page.
if sh tools/areacore/build.sh openhfta && "$VENV_BIN/python" -m pip install -q -r requirements-area.txt; then
  echo "\"Analyze an area\" is ready."
else
  echo "Note: \"Analyze an area\" couldn't be set up; the rest of the app will work."
fi
if [ "$(uname -m)" = "x86_64" ]; then
  sh tools/fastcore/build.sh openhfta openhfta || echo "Note: using the standard engine, which is slower."
fi
echo
echo "Done. Start the app with:  ./run.sh"
