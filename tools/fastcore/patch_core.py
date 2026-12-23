"""Make a faster copy of the OpenHFTA core that returns the same bits.

Most of the core's time goes into x87 TAN, COS and SIN of a ray angle that has not
changed since the last terrain segment. This script writes copies of the two source
files that keep those values in 80-bit variables and recompute them only when the
angle changes. The x87 unit gives the same 80-bit value for the same angle, so every
later rounding, and therefore every output, is unchanged. tools/fastcore/check.py
compares the result with the stock core bit for bit; the Docker build runs it.

Nothing about the model is changed: no formula, constant, threshold or loop count.

Usage: python tools/fastcore/patch_core.py YTWCore1.f90 OtherProgs.f90 OUT_DIR
(YTWCore1.f90 may be the copy tools/userpat makes for imported patterns.)
"""
import re
import sys
from pathlib import Path


def sub(src, old, new, count):
    n = src.count(old)
    if n != count:
        raise SystemExit(f"expected {count} of {old!r}, found {n}: upstream changed?")
    return src.replace(old, new)


def after(src, line, new, count=1):
    """Insert `new` below each line that starts with `line` (ignoring indentation)."""
    pat = re.compile(rf"^([ \d]*){re.escape(line)}[^\n]*\n", re.M)
    src, n = pat.subn(lambda m: m.group(0) + "".join(f"{' ' * len(m.group(1))}{x}\n" for x in new), src)
    if n != count:
        raise SystemExit(f"expected {count} of line {line!r}, found {n}: upstream changed?")
    return src


def cache_angle(src, angle, name, uses, sets):
    """Replace TAN/COS of `angle` with cached values, refreshed after each assignment in `sets`."""
    src = sub(src, f"TAN({angle})", f"Tan{name}", uses[0])
    src = sub(src, f"COS({angle})", f"Cos{name}", uses[1])
    for line in sets:
        src = after(src, line, [f"Tan{name} = TAN({angle})", f"Cos{name} = COS({angle})"])
    return src


def patch_main(src):
    i = src.index("\nsubroutine REFL(")
    main, refl = src[:i], src[i:]

    # Ray sweep and the reflection-diffraction aiming loop.
    main = cache_angle(main, "AngleOutRad", "Out", (3, 3), [
        "AngleOutRad = (LaunchIdxQ * DEG2RAD) / 4.0",
        "AngleOutRad = SegmentAngleRad * 2.0 - AngleOutRad",
        "AngleOutRad = -(DEG2RAD * 90.0)",
        "AngleOutRad = RayAngle0"])
    main = cache_angle(main, "RayAngle", "Ray", (2, 3), [
        "RayAngle = RayAngle0",
        "RayAngle = SegAngle * 2.0 - RayAngle",
        "RayAngle = -(DEG2RAD * 90.0)"])
    # Line-of-sight scan from each antenna to each diffraction edge.
    main = sub(main, "TAN(LaunchAngle)", "TanLaunch", 1)
    main = after(main, "LaunchAngle = ATN4(DG(M), HG(M)", ["TanLaunch = TAN(LaunchAngle)"])
    main = after(main, "real*4, external :: ATN4", ["real(10) TanOut, CosOut, TanRay, CosRay, TanLaunch"])

    # REFL, the terrain ray tracer that every diffracted ray goes through.
    refl = cache_angle(refl, "RayAngle", "Ray", (2, 3), [
        "RayAngle = RayAngle0",
        "RayAngle = SegmentAngleRad * 2.0 - RayAngle"])
    refl = after(refl, "real*4, external :: ATN4", ["real(10) TanRay, CosRay"])
    return main + refl


def patch_other(src):
    src = sub(src, "a_pm = COS(delta*0.5) *  COS(delta*0.5) * 2.0", "a_pm = CosHalf * CosHalf * 2.0", 1)
    src = after(src, "delta = REAL(N_int) * TWO_PI * n_wedge - psi_work", ["CosHalf = COS(delta*0.5)"])
    return after(src, "complex*8, external :: FFCT", ["real(10) CosHalf"])


if __name__ == "__main__":
    main_f90, other_f90, out = map(Path, sys.argv[1:4])
    (out / "YTWCore1_fast.f90").write_text(patch_main(main_f90.read_text()))
    (out / "OtherProgs_fast.f90").write_text(patch_other(other_f90.read_text()))
    print(f"wrote {out}/YTWCore1_fast.f90 and OtherProgs_fast.f90")
