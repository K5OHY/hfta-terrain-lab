#!/bin/sh
# Build libopenytwcore_pat.so (imported antenna patterns) next to the stock core.
# Usage: tools/userpat/build.sh OPENHFTA_SRC_DIR OUT_DIR
# Same compiler flags as the upstream Makefile.
set -e
SRC="$1"; OUT="$2"; HERE="$(cd "$(dirname "$0")" && pwd)"
TMP="$(mktemp -d)"
"${PYTHON:-python3}" "$HERE/patch_core.py" "$SRC" "$TMP/YTWCore1_pat.f90"
FFLAGS="-O0 -g -mfpmath=387 -fexcess-precision=fast -ffast-math -fno-associative-math -fno-reciprocal-math -fcheck=all -ffree-line-length-none -fPIC"
gfortran $FFLAGS -c -o "$TMP/a.o" "$TMP/YTWCore1_pat.f90"
gfortran $FFLAGS -c -o "$TMP/b.o" "$SRC/src/OtherProgs.f90"
gfortran -shared $HFTA_LDFLAGS -o "$OUT/libopenytwcore_pat.so" "$TMP/a.o" "$TMP/b.o"
rm -rf "$TMP"
echo "built $OUT/libopenytwcore_pat.so"
