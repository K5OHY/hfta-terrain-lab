"""Make a copy of the OpenHFTA core that can use an imported antenna pattern.

The validated core (libopenytwcore) is left untouched; built-in antennas keep
using it. This script writes a patched YTWCore1.f90 for a second library,
libopenytwcore_pat, where the element pattern

    COS(angle * PATTERN_ELEV_NORM60_OVER_BW)

is replaced by ELEMSHAPE(angle). ELEMSHAPE returns exactly that while no
pattern is loaded, and otherwise interpolates a table set with SETUSERPAT:
the free-space field amplitude at 0.1° steps of |elevation| from 0 to 90°,
relative to the dipole gain factor the caller selects (antenna type 1).

Usage: python tools/userpat/patch_core.py OPENHFTA_SRC_DIR OUT_F90
"""
import re
import sys
from pathlib import Path

FUNCS = """

! ---- added for HFTA Terrain Lab: imported antenna patterns ----
real*4 function ELEMSHAPE(AngRad)
    implicit none
    real*4 AngRad, Deg, Frac
    integer*4 I
    real*4 DG(0:150), HG(0:150), FREQ_MHZ, SOIL_EPSR, SOIL_COND_PARAM, k, LAMBDA_FT, PATTERN_ELEV_NORM60_OVER_BW, ARRAY_PATTERN_SCALE
    common /Params/ DG, HG, FREQ_MHZ, SOIL_EPSR, SOIL_COND_PARAM, k, LAMBDA_FT, PATTERN_ELEV_NORM60_OVER_BW, ARRAY_PATTERN_SCALE
    integer*4 UPUse
    real*4 UPAmp(0:900)
    common /UserPat/ UPUse, UPAmp
    if (UPUse == 0) then
        ELEMSHAPE = COS(AngRad * PATTERN_ELEV_NORM60_OVER_BW)
        return
    end if
    Deg = ABS(AngRad) * 57.29578 * 10.0
    if (Deg >= 900.0) then
        ELEMSHAPE = UPAmp(900)
        return
    end if
    I = INT(Deg)
    Frac = Deg - REAL(I)
    ELEMSHAPE = UPAmp(I) * (1.0 - Frac) + UPAmp(I + 1) * Frac
end function

subroutine SETUSERPAT(Amp, UseIt)
    implicit none
    real*4 Amp(0:900)
    integer*4 UseIt
    integer*4 UPUse
    real*4 UPAmp(0:900)
    common /UserPat/ UPUse, UPAmp
    UPAmp = Amp
    UPUse = UseIt
end subroutine
"""


def patch(src: str) -> str:
    pat = re.compile(r"COS\((\w+) \* PATTERN_ELEV_NORM60_OVER_BW\)")
    out, n = pat.subn(r"ELEMSHAPE(\1)", src)
    if n != 3:
        raise SystemExit(f"expected 3 element-pattern expressions, found {n}: upstream changed?")
    head = "subroutine YTWCore1 ("
    i = out.index(head)
    j = out.index("implicit none", i) + len("implicit none")
    out = out[:j] + "\n    real*4 ELEMSHAPE" + out[j:]
    return out + FUNCS


if __name__ == "__main__":
    src_dir, dest = Path(sys.argv[1]), Path(sys.argv[2])
    dest.write_text(patch((src_dir / "src" / "YTWCore1.f90").read_text()))
    print(f"wrote {dest}")
