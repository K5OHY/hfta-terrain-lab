"""Requests, terrain profiles and the full calculation, independent of any web framework.

The FastAPI server (server.py) and a future Streamlit page are thin adapters
around `analyze()`, `sweep()` and `options()` here.
"""

import math
import os
from dataclasses import dataclass, fields, replace
from functools import lru_cache

import numpy as np

from . import aoa, analysis, engine, highangle, patterns, places, profiles, terrain, vertical
from .version import MODEL_VERSION

FT_PER_M = engine.FT_PER_M
BANDS = {"160m": 1.83, "80m": 3.65, "60m": 5.36, "40m": 7.1, "30m": 10.1, "20m": 14.2,
         "17m": 18.1, "15m": 21.2, "12m": 24.9, "10m": 28.4}
ANTENNAS = {  # id -> (label, OpenHFTA type; None for verticals)
    "dipole": ("Dipole", "Dipole"),
    "2el": ("2-element Yagi", "2-el Yagi"),
    "3el": ("3-element Yagi", "3-el Yagi"),
    "4el": ("4-element Yagi", "4-el Yagi"),
    "5el": ("5-element Yagi", "5-el Yagi"),
    "6el": ("6-element Yagi", "6-el Yagi"),
    "8el": ("8-element Yagi", "8-el Yagi"),
}
CUSTOM = "custom"   # an imported free-space pattern (patterns.py), run on the patched core
# More antennas: free-space patterns of our own NEC models (tools/antennas/designs.py),
# run on the patched core like an imported pattern.
LIBRARY_PATH = os.path.join(os.path.dirname(__file__), "data", "antennas.json")
LIBRARY = {}
if engine.user_patterns_available():
    try:
        import json as _json
        LIBRARY = {k: v for k, v in _json.load(open(LIBRARY_PATH)).items() if not v.get("check_only")}
    except (OSError, ValueError):
        LIBRARY = {}
    for _k, _v in LIBRARY.items():
        ANTENNAS[_k] = (_v["label"], None)
    ANTENNAS[CUSTOM] = ("Your antenna (import a pattern)", None)
# The vertical is our own experimental model (vertical.py). The page keeps it locked until the visitor has read why.
ANTENNAS[vertical.ID] = (vertical.LABEL, None)
# Amateur band edges (MHz, widest common allocation) for checking an exact frequency.
BAND_EDGES = {"160m": (1.8, 2.0), "80m": (3.5, 4.0), "60m": (5.25, 5.45), "40m": (7.0, 7.3),
              "30m": (10.1, 10.15), "20m": (14.0, 14.35), "17m": (18.068, 18.168), "15m": (21.0, 21.45),
              "12m": (24.89, 24.99), "10m": (28.0, 29.7)}
MHZ_RANGE = (1.8, 30.0)  # the range this app accepts; OpenHFTA's documented scope is about 3-30 MHz
USDA = "usda"           # soil estimated on the page from the USDA soil survey (static/soil.js), sent as eps and sigma_ms
SOILS = {k.lower().replace(", ", "-").replace(" ", "-"): k for k in engine.SOIL_TYPES}
SELECTED_ANGLES = [1, 2, 3, 5, 7, 10, 15, 20, 25, 30, 35, 45, 60, 90]
ANGLES = highangle.FULL  # 0.25-90° in 0.25° steps
SLOPE_OVER_M = 1000.0    # "ground in front" is the average slope over the first km
CORE_MAX_DEG = 34.5      # OpenHFTA output is used up to here; above it, the continuation
DENSE_STEP_M = 30.0      # location profiles are sampled this densely, then reduced to the core's budget
REDUCTION_WARN_M = 2.0   # warn when the reduced profile misses the dense one by more than this


class InputError(ValueError):
    """A request that can't be calculated as given (HTTP 400)."""


class TerrainUnavailable(RuntimeError):
    """No terrain could be read for the location (HTTP 502)."""


class Cancelled(RuntimeError):
    """The caller stopped waiting (e.g. the browser closed the request)."""


@dataclass
class Request:
    lat: float | None = None
    lon: float | None = None
    brg: float = 45
    ant: str = "3el"
    band: str = "20m"
    h_ft: float = 70
    n: int = 1                     # antennas on the tower: 1 to 4
    custom: str = ""               # custom heights in feet, e.g. "40 80*"
    soil: str = "average"
    dist_km: float = 4.4
    low: tuple = (1.0, 10.0)
    high: tuple = (10.0, 25.0)
    move_ft: float = 0.0
    diffraction: bool = True
    profile_text: str | None = None  # a .PRO profile instead of a location
    mhz: float | None = None         # exact frequency; None = the band preset
    long_path: bool = False          # score the path the long way around the globe
    region: str | None = None        # target region for the Figure of Merit; None = the one the beam points at
    pattern_text: str | None = None  # imported free-space elevation pattern, used when ant == "custom"
    pattern_name: str | None = None
    base_ft: float = vertical.DEFAULT_BASE_FT   # the vertical only: height of its base, and how many radials
    radials: int = vertical.DEFAULT_RADIALS
    eps: float | None = None         # with soil "usda", the vertical only: the estimated dielectric constant
    sigma_ms: float | None = None    # ... and conductivity, mS/m

    @classmethod
    def from_dict(cls, d):
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})

    def validate(self):
        """The same limits the web API enforces, for callers without it."""
        def finite(x):
            return x is None or (isinstance(x, (int, float)) and math.isfinite(x))
        nums = [self.lat, self.lon, self.brg, self.h_ft, self.dist_km, self.move_ft, *self.low, *self.high]
        if not all(finite(x) for x in nums):
            raise InputError("Settings must be finite numbers.")
        if self.lat is not None and not -85 <= self.lat <= 85:
            raise InputError("Latitude must be between −85 and 85.")
        if self.lon is not None and not -180 <= self.lon <= 180:
            raise InputError("Longitude must be between −180 and 180.")
        if not 0 <= self.brg < 360:
            raise InputError("Heading must be 0 to 359.99°.")
        if not 0 <= self.h_ft <= 2000 or not 1 <= self.n <= 4:
            raise InputError("Height must be 0–2000 ft with 1 to 4 antennas.")
        if not 0.3 <= self.dist_km <= 20 or not 0 <= self.move_ft <= 5000:
            raise InputError("Terrain distance must be 0.3–20 km and setback 0–5000 ft.")
        for lo, hi in (self.low, self.high):
            if not 0.25 <= lo < hi <= 90:
                raise InputError("Angle windows must increase from 0.25° to 90°.")
        if not finite(self.base_ft):
            raise InputError("Settings must be finite numbers.")
        if self.mhz is not None and not (finite(self.mhz) and MHZ_RANGE[0] <= self.mhz <= MHZ_RANGE[1]):
            raise InputError("Frequency must be 1.8 to 30 MHz.")
        if self.profile_text is not None and len(self.profile_text) > 1_000_000:
            raise InputError("The profile is too long.")
        if self.pattern_text is not None and len(self.pattern_text) > 2_000_000:
            raise InputError("The pattern file is too long.")
        return self


_profiles = {}


def _profile(lat, lon, brg, length_m):
    """(dist m, height m, source, provenance); a miss that fell back to AWS isn't cached."""
    key = (lat, lon, brg, length_m)
    if key in _profiles:
        return _profiles[key]
    d, h, prov = terrain.profile_with_provenance(lat, lon, brg, length_m, DENSE_STEP_M)
    res = (d, h, prov["source"], prov)
    if not (res[2] == terrain.SOURCE_AWS and terrain.covered(lat, lon)):
        if len(_profiles) > 4000:
            _profiles.clear()
        _profiles[key] = res
    return res


@lru_cache(maxsize=4096)
def _pattern(d_ft, h_ft, heights_ft, phases, freq, ant, soil, diff, move_ft):
    return engine.pattern(np.array(d_ft), np.array(h_ft), list(heights_ft), list(phases),
                          freq, ant, soil, diff, move_ft)


def _moved(d_m, h_m, move_m):
    """The profile with the tower moved back onto flat ground (as HFTA does)."""
    if move_m <= 0:
        return np.asarray(d_m), np.asarray(h_m)
    return np.concatenate([[0.0], np.asarray(d_m) + move_m]), np.concatenate([[h_m[0]], h_m])


@lru_cache(maxsize=4096)
def _full(d_m, h_m, heights_ft, phases, freq, ant_id, soil, diff, move_ft):
    """(terrain dB, flat dB, info) at ANGLES for any antenna."""
    d_m, h_m = np.array(d_m), np.array(h_m)
    flat_m = np.full(len(h_m), h_m[0])
    epsr, sigma = engine.SOIL_TYPES[soil]
    dm, hm = _moved(d_m, h_m, move_ft / FT_PER_M)
    d_ft, h_ft = tuple(d_m * FT_PER_M), tuple(h_m * FT_PER_M)
    if ant_id.startswith(CUSTOM + ":"):
        table, elem, _ = _PATTERNS[ant_id.split(":", 1)[1]]
        run = lambda hh, mv: engine.pattern(np.array(d_ft), np.array(hh), list(heights_ft), list(phases),
                                            freq, "Dipole", soil, diff, mv, user_amp=table)
        ge, fe, ant = run(h_ft, move_ft), run(np.full(len(d_ft), h_ft[0]), 0.0), None
    else:
        ant, elem = ANTENNAS[ant_id][1], None
        ge = _pattern(d_ft, h_ft, heights_ft, phases, freq, ant, soil, diff, move_ft)
        fe = _pattern(d_ft, tuple(np.full(len(d_ft), h_ft[0])), heights_ft, phases, freq, ant, soil, diff, 0.0)
    g, f = highangle.extend(dm, hm, engine.ANGLES, ge, fe,
                            list(heights_ft), list(phases), freq, ant, epsr, sigma, elem=elem)
    return g, f, {"kind": "horizontal", "used_ft": None, "note": ""}


def _ground(r):
    """The vertical's soil: one of vertical.SOILS, or (dielectric constant, S/m) for the USDA estimate."""
    return (r.eps, r.sigma_ms / 1000) if r.soil == USDA else r.soil


def _curves(r, d_m, h_m, heights, phases, freq, soil, water=()):
    """(terrain dB, flat dB, info) at ANGLES for the request's antenna over a profile that already has any setback."""
    if r.ant not in vertical.VERTICALS:
        return _full(tuple(d_m), tuple(h_m), tuple(heights), tuple(phases), freq, _ant_key(r), soil, r.diffraction, 0.0)
    g, f = vertical.pattern(tuple(map(float, d_m)), tuple(map(float, h_m)), water, r.band, freq, _ground(r), int(r.base_ft), r.radials, tuple(ANGLES))
    return g, f, {"kind": "vertical", "used_ft": r.base_ft, "note": ""}


def _water(r, d_m, h_m, brg=None):
    """Salt water in front of the vertical, in meters from the antenna (after any setback)."""
    if r.ant not in vertical.VERTICALS or r.profile_text or r.lat is None:
        return ()
    move = max(0.0, r.move_ft) / FT_PER_M
    found = vertical.find_water(r.lat, r.lon, r.brg if brg is None else brg, d_m, h_m)
    return tuple((a + move, b + move) for a, b in found)


_PATTERNS = {}   # key -> (core amplitude table, continuation element function, what was read)


def _register_pattern(text, freq=None):
    """Key for an imported pattern. MMANA models are run at the analysis frequency, so the key includes it."""
    import hashlib
    from . import maa
    freq = round(float(freq), 4) if (freq and maa.looks_like_maa(text)) else None
    key = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:20] + (f"@{freq:g}" if freq else "")
    if key not in _PATTERNS:
        try:
            meta = patterns.parse(text, freq_mhz=freq)
        except patterns.PatternError as e:
            raise InputError(str(e))
        el, db = np.array(meta["elev_deg"]), np.array(meta["gain_dbi"])
        table = engine.user_table(el, db)
        elem = lambda e, el=el, db=db: 10 ** (np.interp(np.degrees(np.abs(e)), el, db) / 20)
        if len(_PATTERNS) > 200:
            _PATTERNS.clear()
            _full.cache_clear()
        _PATTERNS[key] = (table, elem, meta)
    return key


def _library_entry(ant, band):
    """(pattern entry, band it was modeled on, or None) for a library antenna; per band where it has one."""
    v = LIBRARY[ant]
    bb = v.get("by_band")
    if not bb:
        return v, None
    if band in bb:
        return bb[band], band
    raise InputError(f"{v['label']} is modeled for {', '.join(b.upper() for b in bb)} only. Pick one of those bands.")


def _library_key(ant, band=None):
    v, used = _library_entry(ant, band)
    key = "lib-" + ant + (f"-{used}" if used else "")
    if key not in _PATTERNS:
        el, db = np.array(v["elev_deg"]), np.array(v["gain_dbi"])
        elem = lambda e, el=el, db=db: 10 ** (np.interp(np.degrees(np.abs(e)), el, db) / 20)
        meta = {"peak_dbi": float(db.max()), "peak_deg": float(el[int(np.argmax(db))]), "gain_0_dbi": float(db[0]),
                "half_power_deg": patterns._half_power(el, db), "freq_mhz": None, "format": "built-in NEC model",
                "elev_deg": v["elev_deg"], "gain_dbi": v["gain_dbi"], "notes": []}
        _PATTERNS[key] = (engine.user_table(el, db), elem, meta)
    return key


def _ant_key(r: Request):
    """The antenna id the calculations use: an imported pattern is "custom:<hash of the file>",
    a modeled library antenna "custom:lib-<id>"."""
    if r.ant in LIBRARY:
        return CUSTOM + ":" + _library_key(r.ant, r.band)
    if r.ant != CUSTOM:
        return r.ant
    if not r.pattern_text:
        raise InputError("Choose an antenna pattern file to begin.")
    return CUSTOM + ":" + _register_pattern(r.pattern_text, frequency(r))


def check_pattern(text: str, band: str | None = None, mhz: float | None = None):
    """Read an antenna pattern file before analysis: what was found, and what to watch."""
    if not engine.user_patterns_available():
        raise InputError("Imported patterns aren't available on this server (patched core not built).")
    if text is None or not text.strip():
        raise InputError("The pattern file is empty.")
    freq = None
    if band:
        freq = frequency(Request(ant=CUSTOM, band=band, mhz=mhz))
    key = _register_pattern(text, freq)
    return {**_PATTERNS[key][2], "key": key}


def _r(x, n=2):
    return [round(float(v), n) for v in x]


def antenna_setup(r: Request):
    """(heights in ft, phases) for the request; InputError if it can't be built."""
    if r.ant not in ANTENNAS:
        raise InputError(f"Unknown antenna {r.ant}")
    if r.band not in BANDS:
        raise InputError(f"Unknown band {r.band}")
    if r.ant in vertical.VERTICALS:   # one vertical; its height is the height of its base
        if r.band not in vertical.BANDS:
            raise InputError(f"The vertical covers {', '.join(b.upper() for b in vertical.BANDS)}. Pick one of those bands.")
        if r.soil == USDA:
            if r.eps is None or r.sigma_ms is None or not (1 <= r.eps <= 90 and 0.01 <= r.sigma_ms <= 6000):
                raise InputError("The soil estimate needs a dielectric constant from 1 to 90 and a conductivity from 0.01 to 6000 mS/m.")
        elif r.soil not in vertical.SOILS:
            raise InputError(f"The vertical has numbers for these soils: {', '.join(SOILS[x] for x in vertical.SOILS)}. Pick one of those.")
        if r.base_ft not in vertical.BASES_FT or r.radials not in vertical.RADIALS:
            raise InputError(f"The vertical's base can be at {', '.join(map(str, vertical.BASES_FT))} ft, with {', '.join(map(str, vertical.RADIALS))} radials.")
        return [float(r.base_ft)], [1]
    if r.custom.strip():
        heights, phases = [], []
        for tok in r.custom.replace(",", " ").split():
            try:
                heights.append(float(tok.rstrip("*")))
            except ValueError:
                raise InputError("Custom heights must be numbers, e.g. 40, 80")
            phases.append(-1 if tok.endswith("*") else 1)
        if not 1 <= len(heights) <= 4:
            raise InputError("Enter 1 to 4 custom heights")
    else:
        n = r.n
        heights = [r.h_ft * (i + 1) / n for i in range(n)]
        phases = [1] * n
    if any(not np.isfinite(h) or not 0 < h <= 2000 for h in heights):
        raise InputError("Horizontal antenna heights must be greater than 0 and no more than 2000 ft.")
    return heights, phases


def frequency(r: Request):
    """The frequency to calculate at: the exact MHz if given (checked against the band's edges), else the preset."""
    if r.band not in BANDS:
        raise InputError(f"Unknown band {r.band}")
    if r.mhz is None:
        return BANDS[r.band]
    lo, hi = BAND_EDGES[r.band]
    if not (isinstance(r.mhz, (int, float)) and math.isfinite(r.mhz)) or not lo <= r.mhz <= hi:
        raise InputError(f"{r.mhz} MHz is outside the {r.band} band ({lo:g}–{hi:g} MHz).")
    return round(float(r.mhz), 4)


def soil_name(r: Request):
    if r.soil == USDA and r.ant in vertical.VERTICALS:
        return "USDA estimate"
    if r.soil not in SOILS:
        raise InputError("Choose a listed ground type.")
    return SOILS[r.soil]


def get_profile(r: Request):
    """(dist m, height m, source name, provenance) for the request's location or uploaded profile."""
    if r.profile_text:
        d_m, h_m = terrain.parse_pro(r.profile_text)   # ValueError -> InputError below
        spacing = np.diff(d_m)
        return d_m, h_m, "Profile file", {
            "source": "Profile file", "product": "uploaded .PRO profile", "points": int(len(d_m)),
            "length_m": float(d_m[-1]), "sampling_step_m": float(np.median(spacing)) if len(spacing) else 0.0,
            "vertical_datum": "as in the file", "interpolation": "none (points used as given)",
            "retrieved": "uploaded with the request", "fallback_reason": None}
    if r.lat is None or r.lon is None:
        raise InputError("Missing location")
    try:
        return _profile(round(r.lat, 5), round(r.lon, 5), round(r.brg % 360, 1), round(r.dist_km, 1) * 1000)
    except Exception as e:
        raise TerrainUnavailable(f"Couldn't read terrain: {e}")


def engine_profile(d_m, h_m, heights_ft, move_ft=0.0):
    """(d, h, stats): the geometry every calculation uses.

    The dense profile is reduced to the core's point budget, leaving room for
    the setback point when the tower is moved back, then moved; so the core,
    the high-angle continuation, the horizon readout and exports all see the
    same profile, and the far end is never dropped.
    """
    move_m = max(0.0, move_ft) / FT_PER_M
    budget = engine.MAX_POINTS - (1 if move_m > 0 else 0)
    d, h, st = profiles.reduce_profile(d_m, h_m, budget, [z / FT_PER_M for z in heights_ft])
    d, h = _moved(d, h, move_m)
    st["setback_m"] = round(move_m, 2)
    return d, h, st


def analyze(r: Request):
    heights, phases = antenna_setup(r)
    freq = frequency(r)
    soil = soil_name(r)
    try:
        d_m, h_m, source, prov = get_profile(r)
    except ValueError as e:
        if isinstance(e, InputError):
            raise
        raise InputError(str(e))

    d_src, h_src = np.asarray(d_m, dtype=float), np.asarray(h_m, dtype=float)
    water = _water(r, d_src, h_src)
    if water:
        h_src = vertical.on_water(d_src, h_src, water, r.move_ft)
    d_m, h_m, red = engine_profile(d_src, h_src, heights, r.move_ft)
    d_src, h_src = _moved(d_src, h_src, red["setback_m"])   # same tower position as the engine's profile
    top_m = max(max(heights), 1) / FT_PER_M
    red["horizon_source_deg"] = round(profiles.horizon_deg(d_src, h_src, top_m), 2)
    red["horizon_engine_deg"] = round(profiles.horizon_deg(d_m, h_m, top_m), 2)
    # the setback is already in the geometry, so the core and continuation get move 0
    gain, flat, info = _curves(r, d_m, h_m, heights, phases, freq, soil, water)
    angles = ANGLES
    if info["kind"] == "vertical":
        heights = [info["used_ft"]]

    d_low = analysis.mean_delta(gain, flat, angles, *r.low)
    d_high = analysis.mean_delta(gain, flat, angles, *r.high)
    p_low = analysis.power_ratio_db(gain, flat, angles, *r.low)
    p_high = analysis.power_ratio_db(gain, flat, angles, *r.high)
    heading = f"{places.compass_name(r.brg)}"
    tone, text = analysis.verdict(d_low, *r.low, heading if not r.profile_text else "this profile")
    idx = [int(np.argmin(abs(angles - a))) for a in SELECTED_ANGLES]
    # Peaks over the full 0.25-90° range; above 34.5° a horizontal peak comes from
    # the simpler continuation model and is flagged as an estimate.
    pk, fpk = int(np.argmax(gain)), int(np.argmax(flat))
    horiz = info["kind"] == "horizontal"
    core = angles <= CORE_MAX_DEG      # for the vertical: the angles it was checked at

    def method_at(a):
        return "experimental vertical" if not horiz else ("OpenHFTA" if a <= CORE_MAX_DEG else "continuation")

    def peak(curve, mask):
        if not mask.any():
            return None
        i = int(np.flatnonzero(mask)[np.argmax(curve[mask])])
        return {"dbi": round(float(curve[i]), 1), "deg": float(angles[i]), "method": method_at(angles[i]),
                "at_edge": i == int(np.flatnonzero(mask)[-1])}   # at the end of its range: may still rise beyond

    def window(lo, hi, mean_db, ratio_db):
        method = ("experimental vertical" if not horiz else "OpenHFTA" if hi <= CORE_MAX_DEG
                  else "continuation" if lo > CORE_MAX_DEG else "OpenHFTA + continuation")
        return {"range_deg": [lo, hi], "mean_db_diff": None if mean_db is None else round(mean_db, 2),
                "power_ratio_db": None if ratio_db is None else round(ratio_db, 2), "method": method}

    every = np.ones(len(angles), dtype=bool)
    lobe_ref = float(gain[core].max()) if core.any() else None
    flat_ref = float(flat[core].max()) if core.any() else None
    warnings = []
    imported = _PATTERNS[_ant_key(r).split(":", 1)[1]][2] if r.ant == CUSTOM else None
    modeled = LIBRARY.get(r.ant)
    if modeled:
        model_label = "OpenHFTA · modeled antenna"
        model_note = ("Up to 34.5° the curve is OpenHFTA's terrain model with this antenna's free-space pattern from "
                      "our NEC model in place of HFTA's built-in one. The dotted continuation above 34.5° is "
                      "experimental; a peak found there is marked ≈.")
        entry, used = _library_entry(r.ant, r.band)
        src = "an MMANA model run in NEC" if modeled.get("by_band") else "our NEC design"
        warnings.append(f"Modeled antenna: {src}, {entry['free_space_gain_dbi']:.1f} dBi in free space, "
                        f"front-to-back {entry['front_to_back_db']:.0f} dB. A real build can differ.")
        if min(heights) + 0.5 < loop_min_ft(r.ant, freq):
            warnings.append(f"This loop is too low to build: on {r.band.upper()} its bottom wire would be under {LOOP_CLEAR_FT:.0f} ft. "
                            f"Set the height to {math.ceil(loop_min_ft(r.ant, freq))} ft or more.")
    elif imported:
        model_label = "OpenHFTA · imported pattern"
        model_note = ("Up to 34.5° the curve is OpenHFTA's terrain model with your antenna's free-space pattern in "
                      "place of HFTA's built-in one. The dotted continuation above 34.5° is experimental; a peak "
                      "found there is marked ≈.")
        pf = imported.get("freq_mhz")
        if pf and abs(pf - freq) / freq > 0.03:
            warnings.append(f"The pattern was modeled at {pf:g} MHz but this analysis is at {freq:g} MHz. "
                            "Use a pattern modeled on this band.")
        warnings += imported["warnings"]
    elif info["kind"] == "horizontal":
        warnings.append("Generic antenna model; element count alone does not specify a manufacturer's pattern.")
        model_label = "OpenHFTA · generic antenna"
        model_note = "Up to 34.5° the curve is OpenHFTA. The dotted continuation above 34.5° is experimental and has not been validated against HFTA or measurements; a peak found there is marked ≈."
    else:
        model_label = "Experimental vertical model"
        model_note = ("Our own wave model of the land, with the antenna, its radials and the soil under it from Antenna Bench's NEC-2 model. "
                      "It agrees with other calculations; it has not been checked on the air. Feed-line current, trees and buildings are not modeled.")
        steep = float((np.abs(np.diff(h_src)) / np.maximum(np.diff(d_src), 1e-6)).max())
        if steep > vertical.STEEP:
            warnings.append(f"Very steep ground on this heading (up to {math.degrees(math.atan(steep)):.0f}°). The vertical's numbers can be "
                            "off by several dB here, and by 10 dB or more near cliffs.")
        if r.soil == USDA and vertical.poorer_than_known(_ground(r), freq):
            warnings.append("This soil is poorer than any there are radial losses for, so the signal strength is probably shown "
                            + ("up to 3 dB too high." if r.base_ft == 0 and r.radials < 8 else "up to about 1 dB too high."))
    if info["note"]:
        warnings.append(info["note"])
    if len(heights) > 1:
        warnings.append("Stack model omits mutual coupling and feed-system losses.")
    if prov.get("fallback_reason"):
        warnings.append(f"AWS Terrain Tiles used instead of the national map: {prov['fallback_reason']}.")
    if red["reduced"] and red["max_error_m"] > REDUCTION_WARN_M:
        warnings.append(f"The engine takes {red['max_points']} terrain points; the reduced profile misses the "
                        f"detailed one by up to {red['max_error_m']:.1f} m.")

    out = {
        "model_version": MODEL_VERSION,
        "provenance": {"terrain": prov, "engine": engine.info(), "continuation": highangle.METHOD if horiz else None,
                       "profile_reduction": red},
        "label": (f"Imported: {r.pattern_name}" if imported and r.pattern_name else ANTENNAS[r.ant][0]), "freq": freq, "soil": soil, "source": source,
        "kind": info["kind"], "note": info["note"],
        "model_from": 34.75 if info["kind"] == "horizontal" else 0.25,
        "model": {"label": model_label, "note": model_note, "experimental": info["kind"] == "vertical", "core_max_deg": 34.5 if info["kind"] == "horizontal" else None},
        "warnings": warnings,
        "heights_ft": _r(heights, 1), "phases": phases,
        "profile": {"d_m": _r(d_m, 1), "h_m": _r(h_m, 1)},
        "profile_source": {"d_m": _r(d_src, 1), "h_m": _r(h_src, 1)} if red["reduced"] else None,
        "reduction": red,
        "angles": _r(angles), "gain": _r(gain), "flat": _r(flat), "delta": _r(gain - flat, 1),
        "summary": {
            "peak": [round(float(gain[pk]), 1), float(angles[pk])],
            "flat_peak": [round(float(flat[fpk]), 1), float(angles[fpk])],
            "peak_at_edge": pk == len(angles) - 1, "flat_peak_at_edge": fpk == len(angles) - 1,
            "peak_estimate": bool(horiz and angles[pk] > 34.5),
            "flat_peak_estimate": bool(horiz and angles[fpk] > 34.5),
            "peak_scope": "OpenHFTA" if horiz else "experimental",
            # separate scopes: core = OpenHFTA's 0.25-34.5 deg; full = 0.25-90 deg including the continuation
            "core_peak": peak(gain, core), "full_peak": peak(gain, every),
            "core_flat_peak": peak(flat, core), "full_flat_peak": peak(flat, every),
            "metrics": {"low": window(*r.low, d_low, p_low), "high": window(*r.high, d_high, p_high),
                        "definitions": {
                            "mean_db_diff": "mean over the window of (terrain dB − flat dB), each 0.25° step counted equally",
                            "power_ratio_db": "10·log10 of (average linear terrain gain ÷ average linear flat gain) over the window",
                            "weighting": "none: no arrival-angle (propagation) weighting is applied"}},
            "low_delta": None if d_low is None else round(d_low, 1),
            "high_delta": None if d_high is None else round(d_high, 1),
            "slope_deg": round(analysis.ground_slope(d_m, h_m, SLOPE_OVER_M), 2),
            "slope_over_km": round(min(SLOPE_OVER_M, float(d_m[-1])) / 1000, 1),
            "horizon_deg": round(analysis.horizon_angle(d_m, h_m, max(max(heights), 1) / FT_PER_M), 1),
            "verdict": {"tone": tone, "text": text},
        },
        "lobes": {"terrain": [(g_, a_, method_at(a_)) for g_, a_ in analysis.lobes(gain, angles, ref_max=lobe_ref)],
                  "flat": [(g_, a_, method_at(a_)) for g_, a_ in analysis.lobes(flat, angles, ref_max=flat_ref)]},
        "nulls": analysis.deep_nulls(gain, angles),
        "selected": [{"angle": a, "terrain": round(float(gain[i]), 1),
                      "flat": round(float(flat[i]), 1),
                      "method": "experimental" if info["kind"] == "vertical" or a > 34.5 else "OpenHFTA",
                      "diff": round(float(gain[i] - flat[i]), 1)}
                     for a, i in zip(SELECTED_ANGLES, idx)],
        "spacing_m": round(float(d_src[1] - d_src[0]), 1) if len(d_src) > 1 else 0,
    }
    if not horiz:
        out["vertical"] = {"base_ft": r.base_ft, "radials": r.radials,
                           "pba_deg": vertical.pseudo_brewster(_ground(r), freq),
                           "pba_salt_deg": vertical.pseudo_brewster("salt-water", freq),
                           "water_m": [[round(a, 1), None if math.isinf(b) else round(b, 1)] for a, b in water]}
    if imported:
        out["pattern_import"] = {k: imported[k] for k in ("peak_dbi", "peak_deg", "gain_0_dbi", "half_power_deg",
                                                           "freq_mhz", "format", "elev_deg", "gain_dbi")}
    # Site score: needs a location (statistics depend on where the station is) and the HFTA range.
    if not r.profile_text and horiz:
        out["aoa"] = aoa.report(r.lat, r.lon, r.brg, r.band, gain, flat, angles, r.region, r.long_path)
    return out


LOOP_CLEAR_FT = 7.0      # lowest sensible height for a loop's bottom wire, clear of people


def loop_min_ft(ant, freq):
    """Lowest height a standing loop can be set to (its height is measured to a point inside it), else 0."""
    below = LIBRARY.get(ant, {}).get("design", {}).get("below_wl")
    return below * 983.571 / freq + LOOP_CLEAR_FT if below else 0.0


def height_scan(r: Request, should_stop=None):
    """Site score at a range of antenna heights, for the current heading, band and region.

    A stack is scaled in proportion (its top antenna goes to each height). Returns
    the Figure of Merit over the terrain and over flat ground at each height, so the
    page can show which heights work best on the path, without chasing one exact value.
    """
    if r.lat is None or r.lon is None or r.profile_text:
        raise InputError("The height scan needs a location.")
    heights, phases = antenna_setup(r)
    if r.ant in vertical.VERTICALS:
        raise InputError("The height scan is for horizontal antennas.")
    freq, soil = frequency(r), soil_name(r)
    reg = aoa.pick_region(r.lat, r.lon, r.brg, r.region, r.long_path)
    pct = aoa.distribution(r.lat, r.lon, reg, r.band, r.long_path) if reg else None
    if pct is None:
        raise InputError("No arrival-angle statistics for this heading; pick a target region.")
    d_src, h_src, _, _ = get_profile(r)
    top = max(heights)
    wavelength_ft = 983.571 / freq
    lo, hi = max(10.0, 0.15 * wavelength_ft, loop_min_ft(r.ant, freq)), min(400.0, 2.5 * wavelength_ft)
    scan = sorted({round(float(x)) for x in np.linspace(lo, hi, 25)} | {round(top)})
    rows = []
    for h in scan:
        if should_stop and should_stop():
            raise Cancelled("scan stopped")
        hs = [z * h / top for z in heights]
        d_m, h_m, _ = engine_profile(np.asarray(d_src, float), np.asarray(h_src, float), hs, r.move_ft)
        g, f, _ = _full(tuple(d_m), tuple(h_m), tuple(hs), tuple(phases), freq, _ant_key(r), soil, r.diffraction, 0.0)
        ft, _ = aoa.figure_of_merit(g, ANGLES, pct)
        ff, _ = aoa.figure_of_merit(f, ANGLES, pct)
        rows.append({"top_ft": h, "fom_terrain_dbi": round(ft, 2), "fom_flat_dbi": round(ff, 2)})
    best = max(rows, key=lambda x: x["fom_terrain_dbi"])
    near = [x["top_ft"] for x in rows if x["fom_terrain_dbi"] >= best["fom_terrain_dbi"] - 0.5]
    return {"region": reg, "region_name": aoa.path_name(reg, r.long_path), "band": r.band, "current_ft": round(top),
            "rows": rows, "best_ft": best["top_ft"], "within_half_db_ft": [min(near), max(near)],
            "stack_ratio": [round(z / top, 3) for z in heights], "model_version": MODEL_VERSION}


PLAN_CLOSE_DB = 1.0      # average scores this close to the best are treated as equal (N6BV puts HFTA's accuracy near 3 dB)
PLAN_MAX_RUNS = 400      # heights x bands x regions in one plan


def _core_gain(d_m, h_m, heights_ft, phases, freq, ant_id, soil, diff):
    """Engine output only (0.25-35°), without the flat-ground run or the continuation."""
    d_ft, h_ft = tuple(np.asarray(d_m) * FT_PER_M), tuple(np.asarray(h_m) * FT_PER_M)
    if ant_id.startswith(CUSTOM + ":"):
        table = _PATTERNS[ant_id.split(":", 1)[1]][0]
        return engine.pattern(np.array(d_ft), np.array(h_ft), list(heights_ft), list(phases),
                              freq, "Dipole", soil, diff, 0.0, user_amp=table)
    return _pattern(d_ft, h_ft, tuple(heights_ft), tuple(phases), freq, ANTENNAS[ant_id][1], soil, diff, 0.0)


def plan_station(r: Request, bands, regions, max_ft=100.0, should_stop=None):
    """One tower height scored on every chosen band toward every chosen region.

    The site score depends on band and direction, so the best height for one path is
    rarely the best for all. For each height this gives how far every path falls below
    its own best height, then the average over the paths, each counted equally.
    `pick_ft` is the lowest height whose average is within PLAN_CLOSE_DB of the best.

    Each path is run with the antenna aimed at the region. A stack keeps its proportions.
    """
    if r.lat is None or r.lon is None or r.profile_text:
        raise InputError("The station plan needs a map location.")
    if r.ant in vertical.VERTICALS:
        raise InputError("The station plan is for horizontal antennas.")
    bands = [b for b in BANDS if b in set(bands)]
    known = {x["id"]: x for x in aoa.regions_from(r.lat, r.lon)}
    regions = [k for k in known if k in set(regions)]
    if not bands or not regions:
        raise InputError("Pick at least one band and one target region.")
    if not (isinstance(max_ft, (int, float)) and math.isfinite(max_ft) and 30 <= max_ft <= 200):
        raise InputError("The tallest height must be 30 to 200 ft.")
    if r.ant == CUSTOM and len(bands) > 1:
        from . import maa
        if not maa.looks_like_maa(r.pattern_text or ""):
            raise InputError("An imported pattern covers one band. Pick just that band, or import an MMANA .maa model.")
    base_heights, phases = antenna_setup(r)
    soil, top = soil_name(r), max(base_heights)
    step = 10 if max_ft <= 120 else 20
    scan = [float(h) for h in range(20, int(max_ft) + 1, step)]
    need = max(loop_min_ft(r.ant, BANDS[b]) for b in bands)
    scan = [h for h in scan if h >= need]
    if not scan:
        raise InputError(f"This loop needs at least {need:.0f} ft on {max(bands, key=lambda b: 1 / BANDS[b]).upper()}. Raise the tallest height or pick higher bands.")
    if len(scan) * len(bands) * len(regions) > PLAN_MAX_RUNS:
        raise InputError("That's too many combinations for one plan. Pick fewer bands or regions, or a lower tallest height.")

    setups, paths, skipped = {}, [], []
    for b in bands:
        rb = replace(r, band=b, mhz=r.mhz if b == r.band else None)
        setups[b] = (frequency(rb), _ant_key(rb))
    profiles_by_region = {}
    for b in bands:            # band by band, the order the page groups the columns in
        for reg in regions:
            pct = aoa.distribution(r.lat, r.lon, reg, b)
            if pct is None:
                skipped.append({"region": reg, "region_name": known[reg]["name"], "band": b})
                continue
            if reg not in profiles_by_region:
                d, h, _, _ = get_profile(replace(r, brg=float(known[reg]["deg"])))
                profiles_by_region[reg] = (np.asarray(d, float), np.asarray(h, float))
            paths.append((b, reg, pct))
    if not paths:
        raise InputError("There are no arrival-angle statistics for these paths. Pick other bands or regions.")

    def score(path, h, flat=False):
        if should_stop and should_stop():
            raise Cancelled("plan stopped")
        b, reg, pct = path
        d, z = profiles_by_region[reg]
        hs = [x * h / top for x in base_heights]
        dm, hm, _ = engine_profile(d, z, hs, r.move_ft)
        if flat:
            dm, hm, _ = engine_profile(d, np.full(len(z), z[0]), hs, 0.0)
        freq, key = setups[b]
        g = _core_gain(dm, hm, hs, phases, freq, key, soil, r.diffraction)
        return aoa.figure_of_merit(g, engine.ANGLES, pct)[0]

    fom = np.array([[score(p, h) for p in paths] for h in scan])
    loss = fom.max(axis=0) - fom
    avg = loss.mean(axis=1)
    best = int(np.argmin(avg))
    pick = next(i for i in range(len(scan)) if avg[i] <= avg[best] + PLAN_CLOSE_DB)
    flat = np.array([score(p, scan[pick], flat=True) for p in paths])
    # N6BV: the ray steps can make one exact height read wrong, so check a foot either side.
    near = [max(abs(score(p, scan[pick] + dh) - fom[pick][j]) for dh in (-1.0, 1.0)) for j, p in enumerate(paths)]
    return {
        "bands": bands, "max_ft": max_ft, "close_db": PLAN_CLOSE_DB,
        "paths": [{"band": b, "region": reg, "region_name": known[reg]["name"], "deg": known[reg]["deg"],
                   "best_ft": scan[int(np.argmax(fom[:, j]))], "terrain_vs_flat_db": round(float(fom[pick][j] - flat[j]), 1),
                   "one_foot_db": round(float(near[j]), 1)}
                  for j, (b, reg, _) in enumerate(paths)],
        "rows": [{"top_ft": h, "avg_loss_db": round(float(avg[i]), 2), "worst_loss_db": round(float(loss[i].max()), 2),
                  "loss_db": _r(loss[i], 1), "fom_dbi": _r(fom[i], 1)} for i, h in enumerate(scan)],
        "best_ft": scan[best], "pick_ft": scan[pick], "skipped": skipped,
        "stack_ratio": [round(x / top, 3) for x in base_heights], "model_version": MODEL_VERSION}


SWEEP_MAX_DEG = 35.0        # the heatmap stays in the validated engine range
SWEEP_RELIEF_BINS = 20       # terrain heights per heading for the top-down relief disc
SWEEP_NULL_DB = 15.0        # hide cells where flat ground is this far below its own peak


def sweep(r: Request, step: int = 10, should_stop=None):
    """Terrain-minus-flat at every heading; should_stop() is checked between headings. Short path only.

    delta: per heading, terrain minus flat at 0.25..35° (None where flat ground has a
    null, because a difference against a null is meaningless).
    dx: per heading, the site score (terrain minus flat, weighted by arrival angles)
    toward the region it points at, or toward a typical DX path when it points at none.
    """
    if r.lat is None or r.lon is None:
        raise InputError("Missing location")
    heights, phases = antenna_setup(r)
    brs, rows, sources = list(range(0, 360, step)), [], set()
    score, dx, pcts, relief = [], [], {}, []
    keep = np.asarray(ANGLES) <= SWEEP_MAX_DEG
    terrain.prefetch_area(r.lat, r.lon, r.dist_km * 1000)
    for b in brs:
        if should_stop and should_stop():
            raise Cancelled("sweep stopped")
        d_m, h_m, src, _ = _profile(round(r.lat, 5), round(r.lon, 5), float(b), round(r.dist_km, 1) * 1000)
        sources.add(src)
        hh = np.asarray(h_m, dtype=float)
        relief.append([round(float(x), 1) for x in
                       (np.array([c.mean() for c in np.array_split(hh, SWEEP_RELIEF_BINS)]) - hh[0])])
        water = _water(r, d_m, h_m, float(b))
        if water:
            h_m = vertical.on_water(d_m, h_m, water, r.move_ft)
        d_m, h_m, _ = engine_profile(d_m, h_m, heights, r.move_ft)
        g, f, _ = _curves(r, d_m, h_m, heights, phases, frequency(r), soil_name(r), water)
        g, f = np.asarray(g)[keep], np.asarray(f)[keep]
        delta = np.round(g - f, 1).astype(object)
        delta[f < f.max() - SWEEP_NULL_DB] = None
        rows.append([None if v is None else float(v) for v in delta])
        sc = _heading_score(r, b, g, f, pcts)
        score.append(sc)
        if r.ant in vertical.VERTICALS:     # no site score: the plain average over the low angles, as in "The short answer"
            low = analysis.mean_delta(g, f, np.asarray(ANGLES)[keep], *r.low)
            dx.append(None if low is None else {"region": None, "low_deg": list(r.low), "delta_db": round(low, 2)})
        else:
            dx.append(sc or _typical_score(r, g, f, pcts))
    return {"bearings": brs, "angles": _r(np.asarray(ANGLES)[keep]), "delta": rows, "sources": sorted(sources),
            "score": score, "dx": dx, "relief": relief, "regions": _sweep_regions(r),
            "null_db": SWEEP_NULL_DB, "model_version": MODEL_VERSION}


def _sweep_regions(r):
    return [{"id": x["id"], "name": x["name"], "deg": x["deg"]} for x in aoa.regions_from(r.lat, r.lon) if not x["near"]]


def _heading_score(r, brg, g, f, cache):
    """Site score (terrain minus flat Figure of Merit) toward the region this heading points at."""
    reg = aoa.auto_region(r.lat, r.lon, brg)
    if reg is None or r.ant in vertical.VERTICALS:
        return None
    if reg not in cache:
        cache[reg] = aoa.distribution(r.lat, r.lon, reg, r.band)
    pct = cache[reg]
    if pct is None:
        return None
    ft, _ = aoa.figure_of_merit(g, ANGLES[:len(g)], pct)
    ff, _ = aoa.figure_of_merit(f, ANGLES[:len(f)], pct)
    return {"region": reg, "fom_terrain_dbi": round(ft, 2), "delta_db": round(ft - ff, 2)}


def _typical_score(r, g, f, cache):
    """Site score against the average arrival angles of every DX region from this station."""
    if r.ant in vertical.VERTICALS:
        return None
    if "_typical" not in cache:
        ds = []
        for reg in aoa.regions_from(r.lat, r.lon):
            if reg["near"]:
                continue
            if reg["id"] not in cache:
                cache[reg["id"]] = aoa.distribution(r.lat, r.lon, reg["id"], r.band)
            if cache[reg["id"]] is not None:
                ds.append(np.asarray(cache[reg["id"]], dtype=float))
        n = min((len(d) for d in ds), default=0)
        cache["_typical"] = np.mean([d[:n] for d in ds], axis=0) if ds else None
    pct = cache["_typical"]
    if pct is None:
        return None
    ft, _ = aoa.figure_of_merit(g, ANGLES[:len(g)], pct)
    ff, _ = aoa.figure_of_merit(f, ANGLES[:len(f)], pct)
    return {"region": None, "fom_terrain_dbi": round(ft, 2), "delta_db": round(ft - ff, 2)}


def options():
    return {"antennas": [{"id": k, "label": v[0],
                          "kind": "vertical" if k in vertical.VERTICALS else "horizontal",
                          "group": ("vertical" if k in vertical.VERTICALS else "import" if k == CUSTOM
                                    else "modeled" if k in LIBRARY else "hfta"),
                          "gain_dbi": LIBRARY[k]["free_space_gain_dbi"] if k in LIBRARY else None,
                          "loop_wl": ([LIBRARY[k]["design"]["below_wl"], LIBRARY[k]["design"]["above_wl"]]
                                      if "below_wl" in LIBRARY.get(k, {}).get("design", {}) else None),
                          "height": "Base height" if k in vertical.VERTICALS else "Height"}
                         for k, v in ANTENNAS.items()],
            "vertical": {"id": vertical.ID, "bands": vertical.BANDS, "soils": list(vertical.SOILS), "bases_ft": vertical.BASES_FT,
                         "radials": vertical.RADIALS},
            "bands": list(BANDS), "soils": [{"id": k, "label": v} for k, v in SOILS.items()],
            "band_info": {b: {"preset_mhz": BANDS[b], "min_mhz": BAND_EDGES[b][0], "max_mhz": BAND_EDGES[b][1]}
                          for b in BANDS}}


def find(q):
    lat, lon, label = places.find(q)   # ValueError if nothing matches
    return {"lat": round(lat, 5), "lon": round(lon, 5), "label": label, "point": places.coordinates(q) is not None}


# There are no statistics for China or the Caribbean. Beijing goes with Japan, the
# nearest region, and the page says so. Nothing is close to the Caribbean, so it gets no score.
AREA_REGION = {"EU": "EU", "JA": "JA", "AS": "JA", "OC": "OC", "SA": "SA", "AF": "AF", "NA": "US"}
BORROWED = {"AS"}      # areas answered by a neighboring region's statistics


def headings(lat, lon):
    """Quick-aim headings, each with the region whose arrival angles answer for it ("none": no statistics)."""
    # A station inside a region still has statistics to the rest of it (the page says stations are all around).
    # Next to a region that only stands in for an area (Japan for Beijing), they no longer describe that path.
    near = {x["id"] for x in aoa.regions_from(lat, lon) if x["near"]}

    def answers(name):
        reg = AREA_REGION.get(name)
        return aoa.NO_REGION if reg is None or (name in BORROWED and reg in near) else reg
    return [{"name": name, "deg": round(places.bearing_to(lat, lon, *pt)) % 360, "pt": [pt[0], pt[1]],
             "region": answers(name)}
            for name, pt in places.DX_AREAS.items()]


def elevation(lat, lon):
    try:
        return {"m": round(terrain.elevation(lat, lon), 1)}
    except Exception as e:
        raise TerrainUnavailable(f"Couldn't read terrain: {e}")


def check_profile(text: str):
    """Read an uploaded .PRO file before analysis: what was understood, and what to watch.

    Returns the units found, size, spacing and height range, notes for the user, and
    the profile written back out in meters (the cleaned file to take into HFTA).
    """
    if text is None or not text.strip():
        raise InputError("The profile file is empty.")
    if len(text) > 1_000_000:
        raise InputError("The profile is too long.")
    try:
        d, h, units = terrain.parse_pro_units(text)
    except ValueError as e:
        raise InputError(str(e))
    step = np.diff(d)
    notes = []
    if units is None:
        notes.append("No 'feet' or 'meters' line at the top, so meters are assumed, as HFTA does. "
                     "If the numbers are in feet, add a first line that says feet.")
    rise = float(h.max() - h.min())
    if rise > 1500:
        notes.append(f"Heights span {rise:.0f} m. Check that the units are right.")
    if d[-1] < 1000:
        notes.append(f"The profile is only {d[-1]:.0f} m long. HFTA profiles usually run 4 km or more, "
                     "so low angles may not be fully covered.")
    if step.min() < 0.5 * step.max() and len(step) > 2:
        notes.append(f"Point spacing varies from {step.min():.0f} m to {step.max():.0f} m. That's fine, "
                     "but low spots between widely spaced points aren't seen.")
    budget = engine.MAX_POINTS
    red = None
    if len(d) > budget:
        _, _, red = profiles.reduce_profile(d, h, budget, ())
        notes.append(f"{len(d)} points; the engine takes {budget}, so it keeps the ridges and the horizon "
                     f"(largest difference {red['max_error_m']:.1f} m).")
    return {
        "units": units or "meters (assumed)", "points": int(len(d)), "length_m": round(float(d[-1]), 1),
        "spacing_m": {"median": round(float(np.median(step)), 1), "min": round(float(step.min()), 1),
                      "max": round(float(step.max()), 1)},
        "height_m": {"start": round(float(h[0]), 1), "min": round(float(h.min()), 1), "max": round(float(h.max()), 1)},
        "engine_points": int(min(len(d), budget)), "reduction": red,
        "notes": notes, "pro_meters": terrain.to_pro(d, h),
        "preview": {"d_m": _r(d, 1), "h_m": _r(h, 1)},
    }


SENS_OFFSET_M = 15.0   # half the 30 m sampling step
SENS_ODD_DB = 0.5      # a height reading this far from both its 1 ft neighbors is flagged
SENS_LIMITS = (0.5, 1.5)   # dB: below the first the result is robust, above the second it is sensitive


def sensitivity(r: Request):
    """Does the result hold up if the terrain is read a little differently?

    Re-runs the same antenna on variations of the profile that are all as plausible
    as the original: the heading 1° either side (map only), the tower 15 m
    forward or back along the heading, the antenna 1 ft lower or higher, and the engine given
    half as many points. Reports
    how much the low-angle comparison, the peak and the site score move.
    """
    heights, phases = antenna_setup(r)
    if r.ant in vertical.VERTICALS:
        raise InputError("The sensitivity check is for horizontal antennas.")
    freq, soil = frequency(r), soil_name(r)
    try:
        d0, h0, _, _ = get_profile(r)
    except ValueError as e:
        if isinstance(e, InputError):
            raise
        raise InputError(str(e))
    d0, h0 = np.asarray(d0, float), np.asarray(h0, float)
    on_map = not r.profile_text
    pct = None
    if on_map and r.lat is not None:
        reg = aoa.pick_region(r.lat, r.lon, r.brg, r.region, r.long_path)
        pct = aoa.distribution(r.lat, r.lon, reg, r.band, r.long_path) if reg else None
    core = ANGLES <= CORE_MAX_DEG

    def run(d, h, budget=None, up_ft=0.0):
        hs = [z + up_ft for z in heights]
        if budget:
            d, h, _ = profiles.reduce_profile(d, h, budget, [z / FT_PER_M for z in hs])
            d, h = _moved(d, h, max(0.0, r.move_ft) / FT_PER_M)
        else:
            d, h, _ = engine_profile(d, h, hs, r.move_ft)
        g, f, _ = _full(tuple(d), tuple(h), tuple(hs), tuple(phases), freq, _ant_key(r), soil, r.diffraction, 0.0)
        i = int(np.argmax(np.where(core, g, -1e9)))
        row = {"mean_db": round(analysis.mean_delta(g, f, ANGLES, *r.low), 2),
               "power_db": round(analysis.power_ratio_db(g, f, ANGLES, *r.low), 2),
               "peak_dbi": round(float(g[i]), 2), "peak_deg": float(ANGLES[i]), "site_db": None}
        if pct is not None:
            row["site_db"] = round(aoa.figure_of_merit(g, ANGLES, pct)[0] - aoa.figure_of_merit(f, ANGLES, pct)[0], 2)
        return row

    rows = [{"label": "As analyzed", **run(d0, h0)}]
    if on_map:
        for db in (-1, 1):
            try:
                d, h, _, _ = _profile(round(r.lat, 5), round(r.lon, 5), round((r.brg + db) % 360, 1),
                                      round(r.dist_km, 1) * 1000)
            except Exception:
                continue
            rows.append({"label": f"Heading {'+' if db > 0 else '−'}1°", **run(np.asarray(d, float), np.asarray(h, float))})
    # The pin placed a little off: same base height, terrain read 15 m nearer or farther.
    fwd = np.interp(np.minimum(d0 + SENS_OFFSET_M, d0[-1]), d0, h0)
    back = np.interp(np.maximum(d0 - SENS_OFFSET_M, 0.0), d0, h0)
    fwd[0] = back[0] = h0[0]
    rows.append({"label": f"Tower {SENS_OFFSET_M:.0f} m forward", **run(d0, fwd)})
    rows.append({"label": f"Tower {SENS_OFFSET_M:.0f} m back", **run(d0, back)})
    # N6BV's manual: the engine's ray steps can make one exact height read wrong, so compare
    # it with a foot either side. If those two agree and this one doesn't, it is the odd one out.
    odd_db = None
    if min(heights) > 2:
        lower, upper = run(d0, h0, up_ft=-1.0), run(d0, h0, up_ft=1.0)
        rows.append({"label": "Antenna 1 ft lower", **lower})
        rows.append({"label": "Antenna 1 ft higher", **upper})
        k = "site_db" if pct is not None else "power_db"
        off = [rows[0][k] - lower[k], rows[0][k] - upper[k]]
        if off[0] * off[1] > 0 and min(map(abs, off)) > SENS_ODD_DB and abs(lower[k] - upper[k]) < min(map(abs, off)):
            odd_db = round(sum(off) / 2, 1)
    rows.append({"label": "Engine given half the points", **run(d0, h0, budget=engine.MAX_POINTS // 2)})

    base = rows[0]
    def spread(key):
        vals = [x[key] for x in rows if x[key] is not None]
        return round(max(abs(v - base[key]) for v in vals), 2) if vals and base[key] is not None else None
    moves = {"mean_db": spread("mean_db"), "power_db": spread("power_db"), "peak_dbi": spread("peak_dbi"),
             "peak_deg": spread("peak_deg"), "site_db": spread("site_db")}
    # The peak angle can jump between two lobes of nearly equal size, so it is shown
    # but doesn't set the level; the dB figures do.
    worst = max(v for k, v in moves.items() if v is not None and k != "peak_deg")
    worst = round(worst, 1)
    level = "robust" if worst <= SENS_LIMITS[0] else "sensitive" if worst > SENS_LIMITS[1] else "moderate"
    return {"rows": rows, "moves": moves, "level": level, "limits_db": SENS_LIMITS,
            "window_deg": list(r.low), "odd_height_db": odd_db, "model_version": MODEL_VERSION}
