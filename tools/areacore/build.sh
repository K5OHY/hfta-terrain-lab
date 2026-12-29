#!/bin/sh
# Build the quick C port of the engine that colors whole areas ("Analyze an area").
# Usage: tools/areacore/build.sh OUT_DIR      Needs gcc or clang (CC=... to choose).
# HFTA_PORTABLE=1 makes one that runs on any 64-bit Intel or AMD chip, for a copy given to other people, and a second one
# for newer chips, a quarter faster. The app asks the first one which to use (cpu.c).
# hfta.c is the same file as scoring/fast/hfta.c in K5OHY/pota-terrain: a port of the OpenHFTA core (0BSD).
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
ARCH=""
[ -z "$HFTA_PORTABLE" ] && [ "$(uname -m)" = x86_64 ] && grep -qs avx2 /proc/cpuinfo && ARCH="-march=x86-64-v3"
make_one() { "${CC:-gcc}" -O3 $2 -fno-math-errno -shared $HFTA_LDFLAGS -fPIC -fvisibility=hidden -o "$1" "$HERE/hfta.c" "$HERE/cpu.c"; }
make_one "$1/libhfta_area.so" "$ARCH"
rm -f "$1/libhfta_area_newer.so"
if [ -n "$HFTA_PORTABLE" ]; then
  case "$(uname -m)" in
    x86_64) make_one "$1/libhfta_area_newer.so" "-march=x86-64-v3" || echo "Note: only the engine for any chip was built." ;;
  esac
fi
echo "built $1/libhfta_area.so"
