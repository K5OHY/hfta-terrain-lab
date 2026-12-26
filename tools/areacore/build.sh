#!/bin/sh
# Build the quick C port of the engine that colors whole areas ("Analyze an area").
# Usage: tools/areacore/build.sh OUT_DIR      Needs gcc or clang (CC=... to choose).
# HFTA_PORTABLE=1 makes one that runs on any 64-bit Intel or AMD chip, for a copy given to other people.
# hfta.c is the same file as scoring/fast/hfta.c in K5OHY/pota-terrain: a port of the OpenHFTA core (0BSD).
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
ARCH=""
[ -z "$HFTA_PORTABLE" ] && [ "$(uname -m)" = x86_64 ] && grep -qs avx2 /proc/cpuinfo && ARCH="-march=x86-64-v3"
"${CC:-gcc}" -O3 $ARCH -fno-math-errno -shared $HFTA_LDFLAGS -fPIC -fvisibility=hidden -o "$1/libhfta_area.so" "$HERE/hfta.c"
echo "built $1/libhfta_area.so"
