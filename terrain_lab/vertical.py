"""The experimental vertical: a quarter-wave over radials, on real terrain. OpenHFTA is horizontal only, so this is our own.

Two parts are put together:
  * the antenna, its radials and the soil under it: NEC-2 results over level ground from Antenna Bench (data/verticals.json);
  * what the shape of the land and salt water in front change: wave.py.

Soil is one kind for all the land: one of Antenna Bench's four, or any dielectric constant and conductivity (the USDA estimate). Salt water is found where the elevation map is dead level (or below zero) next to the sea.
See VERTICALS.md for what was checked and what wasn't.
"""

import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import engine, wave

FT_PER_M = 3.28084
ID = "vert"
LABEL = "Quarter-wave vertical"
VERTICALS = {ID: LABEL}
DEFAULT_BASE_FT, DEFAULT_RADIALS = 4, 2
SOILS = {"very-poor": "poor", "average": "avg", "very-good": "good", "salt-water": "salt"}   # the app's soils that Antenna Bench has
N_SEG = 10
STEEP = 0.9              # slope (rise over run) from which the page warns: the wave model was off by several dB on such land
# Angles solved; the change against level ground is read between them.
SOLVE = np.unique(np.concatenate([np.arange(.25, 10, .25), np.arange(10, 36, .5), np.arange(36, 91, 2), [90.0]]))
FLOOR_DB = -40.0
DATA = json.loads((Path(__file__).resolve().parent / "data" / "verticals.json").read_text())
BANDS, BASES_FT, RADIALS = list(DATA["gain"]), DATA["bases_ft"], DATA["radials"]


def source(base_ft, freq_mhz):
    """Heights (m) and weights of the pieces of a quarter-wave radiator."""
    quarter = wave.C / freq_mhz / 4
    up = (np.arange(N_SEG) + .5) / N_SEG * quarter
    return base_ft / FT_PER_M + up, np.cos(np.pi / 2 * up / quarter)


def _db(f):
    return 20 * np.log10(np.maximum(np.abs(f), 1e-6))


def constants(soil):
    """(dielectric constant, conductivity in S/m) of a soil, given by name or already as that pair."""
    return engine.SOIL_TYPES[_name(soil)] if isinstance(soil, str) else soil


def _size(soil, freq):
    return math.log(abs(complex(soil[0], -soil[1] / (2 * math.pi * freq * 1e6 * 8.854e-12))))


def pseudo_brewster(soil, freq):
    """Degrees above flat ground where this soil reflects a vertical's signal most weakly."""
    eps, sigma = constants(soil)
    e, a = complex(eps, -sigma / (2 * math.pi * freq * 1e6 * 8.854e-12)), np.radians(np.arange(.05, 60, .05))
    root = np.sqrt(e - np.cos(a) ** 2)
    return round(float(np.degrees(a[np.argmin(np.abs((e * np.sin(a) - root) / (e * np.sin(a) + root)))])), 1)


def poorer_than_known(soil, freq):
    """Whether a soil is clearly poorer than the poorest one there are radial losses for."""
    return _size(soil, freq) < _size(constants("very-poor"), freq) - .15


KNOWN = np.arange(4, 62, 2)                                # NEC's table is coarse below this; above it there is little signal to compare


def _fix(band, soil, base_ft, radials, freq):
    """Antenna Bench's gain less wave.py's level-ground field, dB at KNOWN: the radial and soil loss, for one of its four soils."""
    z, w = source(base_ft, freq)
    nec = np.array(DATA["gain"][band][SOILS[soil]][str(base_ft)][str(radials)])[KNOWN // 2]
    return nec - _db(wave.flat_field(z, w, freq, wave.impedance(freq, *constants(soil)), KNOWN))


@lru_cache(maxsize=512)
def _level(band, soil, base_ft, radials, freq):
    """(dB to add to wave.py's level-ground field, that field in dB) at SOLVE."""
    z, w = source(base_ft, freq)
    if isinstance(soil, str):
        fix = _fix(band, soil, base_ft, radials, freq)
    else:                                                  # between the four soils, by the size of the complex dielectric constant
        size = lambda s: _size(s, freq)
        have = sorted(SOILS, key=lambda s: size(constants(s)))
        fixes = np.array([_fix(band, s, base_ft, radials, freq) for s in have])
        at = [size(constants(s)) for s in have]
        fix = np.array([np.interp(size(soil), at, col) for col in fixes.T])
    return np.interp(SOLVE, KNOWN, fix), _db(wave.flat_field(z, w, freq, wave.impedance(freq, *constants(soil)), SOLVE))


def _name(soil):
    return next(v for v in engine.SOIL_TYPES if v.lower().replace(", ", "-").replace(" ", "-") == soil)


@lru_cache(maxsize=1024)
def pattern(d_m, h_m, water, band, freq, soil, base_ft, radials, angles):
    """(gain over the terrain, gain over level ground) in dBi at the angles. Arguments are tuples so results can be kept.

    water: ((from m, to m), ...) stretches of salt water along the heading.
    """
    fix, flat = _level(band, soil, base_ft, radials, freq)
    z, w = source(base_ft, freq)
    land = wave.impedance(freq, *constants(soil))
    salt = wave.impedance(freq, *engine.SOIL_TYPES["Salt water"])

    def ground(x):
        out = np.full(len(x), land)
        for a, b in water:
            out[(x >= a) & (x < b)] = salt
        return out
    terr = flat if np.ptp(h_m) == 0 and not water else _db(wave.field(d_m, h_m, z, w, freq, ground, SOLVE))
    at = np.asarray(angles, float)
    # between the solved angles the strength over level ground is smooth apart from the zenith, so read both the same way
    read = lambda v: np.maximum(np.interp(at, SOLVE, v + fix), FLOOR_DB)
    return read(terr), read(flat)


# ------------------------------------------------------------------ salt water along a heading
@lru_cache(maxsize=1)
def _sea():
    with np.load(Path(__file__).resolve().parent / "data" / "sea.npz") as z:
        return np.unpackbits(z["bits"]).reshape(z["shape"]).astype(bool)


def find_water(lat, lon, brg, d_m, h_m):
    """Stretches of salt water along the heading, as ((from m, to m), ...), the last one endless if the profile ends in it.

    The elevation map has no water layer, so this looks for ground at sea level that is dead level, or below zero, close to the
    sea on a coarse world map. Marsh, beaches and rivers above the tide are left as land; a dredged or walled-off pond may not be."""
    d, h = np.asarray(d_m, float), np.asarray(h_m, float)
    low = np.abs(h) < 3
    if low.sum() < 2:
        return ()
    rad = np.radians(brg)
    la = lat + d * np.cos(rad) / 111320
    lo = lon + d * np.sin(rad) / (111320 * np.cos(np.radians(lat)))
    r = np.clip(((90 - la) * 50).astype(int), 0, 8999)
    c = ((lo + 180) * 50).astype(int) % 18000
    sea = _sea()
    near = lambda k: np.any([sea[np.clip(r + i, 0, 8999), (c + j) % 18000] for i in range(-k, k + 1) for j in range(-k, k + 1)], axis=0)
    close = near(2)
    if not close.any():
        return ()
    step = np.abs(np.diff(h)) < .02
    level = np.zeros(len(h), bool)
    level[1:-1] = step[1:] & step[:-1]
    level[:-1] |= level[1:] & step
    level[1:] |= level[:-1] & step
    wet = (level & (np.abs(h) < 1) & close) | ((h < 0) & near(0)) | ((h < 0) & level & close)
    wet |= (np.abs(h) < 1e-6) & near(0)
    for order in (range(1, len(h)), range(len(h) - 2, -1, -1)):          # the shallows, where the map gives the sea bed
        for i in order:
            wet[i] |= h[i] < 0 and wet[i - 1 if order.step > 0 else i + 1]
    out, i, n = [], 0, len(d)
    while i < n:
        if not wet[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and wet[j + 1]:
            j += 1
        a = 0.0 if i == 0 else float(d[i - 1] + d[i]) / 2
        b = float("inf") if j == n - 1 else float(d[j] + d[j + 1]) / 2
        out.append((a, b))
        i = j + 1
    return tuple(out)


def on_water(d_m, h_m, water, move_ft=0.0):
    """The profile with the sea at its surface where the map gives the sea bed."""
    d, h = np.asarray(d_m, float) + max(0.0, move_ft) / FT_PER_M, np.asarray(h_m, float).copy()
    for a, b in water:
        wet = (d >= a) & (d < b)
        h[wet] = np.maximum(h[wet], -1.0)
    return h
