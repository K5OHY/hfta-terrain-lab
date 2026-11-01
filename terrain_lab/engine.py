"""Thin wrapper around the OpenHFTA Fortran core (libopenytwcore).

Mirrors hfta.py's analyze() from github.com/RioDXGroup/openhfta, but takes
profile arrays directly instead of a .PRO file path.
"""

import ctypes
import os
import threading
from pathlib import Path

import numpy as np

FT_PER_M = 3.28084
MAX_POINTS = 148  # the core's profile arrays are 0:150 with a zero end marker
ANGLES = np.arange(0.25, 35.25, 0.25)  # 140 output bins, fixed by the core

ANTENNA_TYPES = {
    "Dipole": 1,
    "2-el Yagi": 2,
    "3-el Yagi": 3,
    "4-el Yagi": 4,
    "5-el Yagi": 5,
    "6-el Yagi": 6,
    "8-el Yagi": 7,  # core has no 7-el; type 7 is the 8-el pattern
}

# (relative permittivity, conductivity S/m), as in the original HFTA GUI
SOIL_TYPES = {
    "Very poor": (5.0, 0.001),
    "Sandy, dry": (10.0, 0.002),
    "Poor": (13.0, 0.002),
    "Average": (13.0, 0.005),
    "Good": (14.0, 0.010),
    "Very good": (20.0, 0.030),
    "Fresh water": (81.0, 0.001),
    "Salt water": (80.0, 5.0),
}

_LIB_NAMES = ("libopenytwcore.so", "libOpenYTWCore.dylib", "OpenYTWCore.dll")
UPSTREAM = "https://github.com/RioDXGroup/openhfta"
UPSTREAM_COMMIT = "7d62e863f1d27372c97df3ac6ef53092fb58bd50"   # source of the bundled library (BASELINE.md)
_info = None


def info():
    """Which core library results come from: file name, SHA-256 and upstream source."""
    global _info
    if _info is None:
        import hashlib
        lib = Path(_find_lib())
        _info = {"core": "OpenHFTA YTWCore1", "library": lib.name,
                 "sha256": hashlib.sha256(lib.read_bytes()).hexdigest(),
                 "upstream": UPSTREAM, "upstream_commit": UPSTREAM_COMMIT}
    return _info
# The core keeps state in Fortran COMMON blocks, so calls must not overlap.
_lock = threading.Lock()
_func = None


def _find_lib():
    env = os.environ.get("OPENHFTA_LIB")
    if env:
        return env
    here = Path(__file__).resolve().parent
    # the package's own folder, then the project root (where openhfta/ is checked out)
    for d in (here / "openhfta", here, here.parent / "openhfta", here.parent):
        for name in _LIB_NAMES:
            if (d / name).exists():
                return str(d / name)
    raise FileNotFoundError(
        "OpenHFTA core library not found. Run setup.sh, or set OPENHFTA_LIB "
        "to the path of libopenytwcore."
    )


def _core():
    global _func
    if _func is None:
        f = ctypes.CDLL(_find_lib()).ytwcore1_
        f_real = ctypes.POINTER(ctypes.c_float)
        f_int = ctypes.POINTER(ctypes.c_int16)
        f.argtypes = [f_real, f_real, f_real, f_real, f_real, f_real,
                      f_int, f_int, f_int, f_real, f_real, f_int]
        f.restype = None
        _func = f
    return _func


def pattern(dist_ft, height_ft, ant_heights_ft, ant_phases, freq_mhz,
            antenna_type="Dipole", soil="Average", diffraction=True,
            move_back_ft=0.0):
    """Return 140 gain values (dB) for elevation angles ANGLES.

    dist_ft/height_ft: terrain profile starting at the tower (distance 0).
    ant_heights_ft: up to 4 stacked element heights above the tower base.
    ant_phases: 1 for 0 degrees, -1 for 180 degrees, one per height.
    """
    dist = np.asarray(dist_ft, dtype=float)
    hgt = np.asarray(height_ft, dtype=float)
    if move_back_ft > 0:
        # Same as HFTA's "move tower": insert flat ground behind the old spot.
        dist = np.concatenate([[0.0], dist + move_back_ft])
        hgt = np.concatenate([[hgt[0]], hgt])

    if len(dist) > MAX_POINTS:
        # Never truncate silently: the far end (often the obstruction that matters) would vanish.
        raise ValueError(f"The core takes at most {MAX_POINTS} profile points; got {len(dist)}"
                         + (" after the tower setback point" if move_back_ft > 0 else "")
                         + ". Reduce the profile first (terrain_lab.profiles.reduce_profile).")
    dg0 = np.zeros(151, dtype=np.float32)
    hg0 = np.zeros(151, dtype=np.float32)
    n = len(dist)
    dg0[1:n + 1] = dist[:n]
    hg0[1:n + 1] = hgt[:n]

    hant = np.zeros(4, dtype=np.float32)
    phases = np.ones(4, dtype=np.int16)
    for i, (h, p) in enumerate(list(zip(ant_heights_ft, ant_phases))[:4]):
        hant[i] = h
        phases[i] = p

    epsr, sigma = SOIL_TYPES[soil]
    out = np.zeros(140, dtype=np.float32)
    real = lambda v: ctypes.byref(ctypes.c_float(v))
    short = lambda v: ctypes.byref(ctypes.c_int16(v))
    ptr_r = lambda a: a.ctypes.data_as(ctypes.POINTER(ctypes.c_float))

    with _lock:
        _core()(ptr_r(dg0), ptr_r(hg0), ptr_r(hant), real(freq_mhz),
                real(epsr), real(sigma), short(ANTENNA_TYPES[antenna_type]),
                short(0 if diffraction else 1), short(0), real(0.0),
                ptr_r(out), phases.ctypes.data_as(ctypes.POINTER(ctypes.c_int16)))
    return out.astype(float)


def flat_profile(dist_ft, base_ft):
    """Flat ground at the tower's base height, same sample spacing."""
    return np.asarray(dist_ft, dtype=float), np.full(len(dist_ft), float(base_ft))
