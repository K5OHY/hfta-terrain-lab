#!/bin/sh
# Build the faster cores that serve the site, next to the stock ones:
#   libopenytwcore_fast.so      built-in antennas
#   libopenytwcore_pat_fast.so  imported and modeled antenna patterns
# Usage: tools/fastcore/build.sh OPENHFTA_SRC_DIR OUT_DIR
# Same compiler flags as the upstream Makefile. HFTA_LDFLAGS adds to the link, PYTHON names the Python to use. Run check.py on the result.
set -e
SRC="$1"; OUT="$2"; HERE="$(cd "$(dirname "$0")" && pwd)"
FFLAGS="-O0 -g -mfpmath=387 -fexcess-precision=fast -ffast-math -fno-associative-math -fno-reciprocal-math -fcheck=all -ffree-line-length-none -fPIC"
build() {   # YTWCore1 source, library name
  TMP="$(mktemp -d)"
  "${PYTHON:-python3}" "$HERE/patch_core.py" "$1" "$SRC/src/OtherProgs.f90" "$TMP"
  gfortran $FFLAGS -c -o "$TMP/a.o" "$TMP/YTWCore1_fast.f90"
  gfortran $FFLAGS -c -o "$TMP/b.o" "$TMP/OtherProgs_fast.f90"
  gfortran -shared $HFTA_LDFLAGS -o "$OUT/$2" "$TMP/a.o" "$TMP/b.o"
  rm -rf "$TMP"
  echo "built $OUT/$2"
}
build "$SRC/src/YTWCore1.f90" libopenytwcore_fast.so
PAT="$(mktemp -d)"
"${PYTHON:-python3}" "$HERE/../userpat/patch_core.py" "$SRC" "$PAT/YTWCore1_pat.f90"
build "$PAT/YTWCore1_pat.f90" libopenytwcore_pat_fast.so
rm -rf "$PAT"
