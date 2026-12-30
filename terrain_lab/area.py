"""Score every spot of an area: how much does the ground help or hurt there, compared with flat ground?

A grid of points over the area runs on the quick C port of the engine (tools/areacore), toward each chosen part of
the world with its own arrival angles. The leaders are then run again on the original engine at five points 20 m
apart, and the score is the mean of the middle three, as on POTA Terrain. Horizontal dipole only.

This is for the app on your own computer: it uses every core. The hosted site doesn't have the pieces it needs.
"""

import ctypes
import json
import math
import multiprocessing
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import aoa, cities, engine, ground, places, salt
from .version import MODEL_VERSION

R_EARTH = 6371008.8
STEP_M = 30.0
DIST = np.arange(0, 4411, STEP_M)       # the same 4.4 km slice of ground as the rest of the app
BLOCKED = -12.0                         # a direction hidden behind a mountain counts as -12 dB, however deep the shadow
SPACINGS = [10, 15, 20, 30, 45, 60, 90, 120, 180, 250, 400]     # meters between points
DETAIL = {"quick": 4000, "normal": 15000, "fine": 60000, "ultra": 500000}      # most points for each choice
FINEST = {"quick": 20, "normal": 10, "fine": 10, "ultra": 10}
MODES = ("full", "map")                 # score the whole area, or only make its 3D map, without the engine
SHARP_KM = 30                           # a 3D map only shows the finer elevation on areas up to about this wide
SHARP = "ultra"                         # the choice that also reads the finer elevation, where there is one
MAX_KM2 = 2600.0                        # about 1,000 square miles
MAX_BOX_KM2 = 8000.0                    # and of the box around it, for a park in pieces
MAX_CELLS = 4e6
ROUGH = 60                              # blocks of elevation: a picture of a bigger box comes from the small copies of the worldwide map
LEADERS, SHOWN, ENDED = 14, 8, 5        # places run on the original engine, best and worst places shown
CHUNK = 60
NONE = -128                                # no score here, in the file of scores toward each target
ANGLES = 140                               # elevation angles the engine works out for each strip of land, 0.25 to 35 degrees
BLOCK_KM = 150.0                        # longest side of the square block for a 3D print
SAVED = Path(os.environ.get("HFTA_AREA_SAVED", Path.home() / ".local" / "share" / "hf-terrain-lab" / "areas"))
LIB, NEWER = "libhfta_area.so", "libhfta_area_newer.so"      # the quick engine for any chip, and for newer Intel and AMD ones

# How far the worldwide elevation maps move a score, from about 5,900 random spots at 20 US places scored with them and with
# USGS bare ground (20 m, dipole at 30 ft, 2026-12-26). By the part of the ground within 500 m that is trees or buildings:
# up to this share, 9 in 10 spots were within this many dB (mean of six regions, one region).
OFF = {"surface": [(.02, .3, .7), (.1, .7, 1.5), (.3, 1.2, 2.2), (.6, 1.7, 2.8), (1.01, 1.9, 3.2)],
       "estimate": [(.02, .4, .9), (.1, .7, 1.5), (.3, 1.0, 2.1), (.6, 1.4, 2.4), (1.01, 1.7, 2.9)]}
TREES = (10, 50, 95)                    # WorldCover: trees, buildings, mangroves
WATER = 80


class AreaError(ValueError):
    """A request that can't be run, with a message for the person."""


@lru_cache(maxsize=1)
def library():
    """The quick engine's file, or None if it isn't built."""
    for d in (Path(__file__).resolve().parent.parent / "openhfta", Path(__file__).resolve().parent):
        if (d / LIB).exists():
            try:
                if (d / NEWER).exists() and ctypes.CDLL(str(d / LIB)).newer():
                    return str(d / NEWER)
            except (OSError, AttributeError):              # one built before there were two
                pass
            return str(d / LIB)
    return None


def available():
    """None if areas can be analyzed here, else why not."""
    if library() is None:
        return "The quick engine isn't built. Run setup.sh again."
    try:
        import rasterio  # noqa: F401
    except ImportError:
        return "The map reader (rasterio) isn't installed. Run setup.sh again."
    return None


# ------------------------------------------------------------------ the request
def rings(ring):
    """An outline as a list of closed lines. A drawn one is a single line of points; a park can have several, with holes and islands."""
    return [ring] if not ring or isinstance(ring[0][0], (int, float)) else ring


def bounds(ring):
    la, lo = zip(*(p[:2] for r in rings(ring) for p in r))
    return min(lo), min(la), max(lo), max(la)


def _crossings(ring, lat):
    """Longitudes where the outline crosses this latitude, from the west. Between the 1st and 2nd is inside, then outside, and so on."""
    a, b, c, d = ring
    on = (a > lat) != (c > lat)
    a, b, c, d = a[on], b[on], c[on], d[on]
    return np.sort((d - b) * (lat - a) / (c - a) + b)


def _edges(ring):
    parts = [np.array([p[:2] for p in r], float) for r in rings(ring)]
    a, b = np.concatenate(parts), np.concatenate([np.roll(p, -1, 0) for p in parts])
    return a[:, 0], a[:, 1], b[:, 0], b[:, 1]


def size_km2(ring):
    """Area inside the outline."""
    w, s, e, n = bounds(ring)
    if len(rings(ring)) > 1:                               # holes and islands: add up 2,000 thin strips
        E, lat = _edges(ring), s + (np.arange(2000) + .5) / 2000 * (n - s)
        wide = sum(np.diff(_crossings(E, v))[::2].sum() * math.cos(math.radians(v)) for v in lat)
        return float(wide * 111.32 * (n - s) * 111.32 / 2000)
    ring = rings(ring)[0]
    la0 = math.radians(sum(p[0] for p in ring) / len(ring))
    xy = [(p[1] * 111.32 * math.cos(la0), p[0] * 111.32) for p in ring]
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(xy, xy[1:] + xy[:1]))) / 2


def inside(ring, lat, lon):
    """Which places are inside the outline (even-odd rule). Quickest when they come row by row."""
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    E, hit = _edges(ring), np.zeros(len(lat), bool)
    row = [0, *(np.flatnonzero(np.diff(lat)) + 1), len(lat)] if len(lat) else []
    for i, j in zip(row, row[1:]):
        x = _crossings(E, lat[i])
        hit[i:j] = (len(x) - np.searchsorted(x, lon[i:j], side="right")) % 2 == 1
    return hit


def grid(ring, detail):
    """Points on an even grid over the area: spacing (m), columns, rows, latitudes and longitudes row by row from the north-west."""
    w, s, e, n = bounds(ring)
    k = 111320 * math.cos(math.radians((s + n) / 2))
    want = max(size_km2(ring) * 1e6 / DETAIL[detail], (e - w) * k * (n - s) * 111320 / MAX_CELLS)
    sp = next((x for x in SPACINGS if x >= FINEST[detail] and x * x >= want), SPACINGS[-1])
    nx, ny = max(1, round((e - w) * k / sp)), max(1, round((n - s) * 111320 / sp))
    return sp, nx, ny, *places_on((w, s, e, n), nx, ny)


def places_on(box, nx, ny):
    """Latitudes and longitudes of the middles of a grid's squares, row by row from the north-west."""
    w, s, e, n = box
    lon, lat = np.meshgrid(w + (np.arange(nx) + .5) / nx * (e - w), n - (np.arange(ny) + .5) / ny * (n - s))
    return lat.ravel(), lon.ravel()


def targets(lat, lon, band, wanted):
    """The chosen regions that have arrival-angle data from here, with bearing and shares; and the names of those that don't."""
    out, missing = [], []
    for r in aoa.regions_from(lat, lon):
        if r["id"] not in wanted:
            continue
        pct = None if r["near"] else aoa.distribution(lat, lon, r["id"], band)
        if pct is None:
            missing.append(r["name"])
        else:
            out.append({"id": r["id"], "name": r["name"], "deg": r["deg"], "pct": [float(v) for v in pct]})
    if cities.KEY in wanted:
        t = cities.target(lat, lon, band)
        if t:
            out.append(t)
        else:
            missing.append(cities.NAME)
    return out, missing


def ways(t):
    """The headings toward a target, with their arrival angles and shares: one, but many for the US population."""
    return t.get("ways") or [{**t, "share": 1.0}]


def directions(T):
    """How many different headings these targets need."""
    return len({x["deg"] for t in T for x in ways(t)})


def _shown(t):
    """A target as the page gets it."""
    out = {k: t[k] for k in ("id", "name", "deg")}
    if "ways" in t:
        by = {}
        for x in t["ways"]:
            by[x["deg"]] = by.get(x["deg"], 0) + x["share"]
        out["ways"] = [{"deg": k, "share": round(v, 3)} for k, v in sorted(by.items())]
    return out


def check(ring, band, height_ft, wanted, detail, mhz, park=None, mode="full", most=MAX_KM2):
    """Everything about a run that is known before it starts. park: the number of the park whose outline this is. mode: one of MODES. most: km2."""
    if mode not in MODES:
        raise AreaError("Unknown kind of map.")
    if not ring or any(len(r) < 3 or not all(math.isfinite(v) for p in r for v in p) for r in rings(ring)):
        raise AreaError("Draw an area first.")
    w, s, e, n = bounds(ring)
    if s < -60 or n > 80:
        raise AreaError("Areas have to be between 60° south and 80° north.")
    if w < -179.9 or e > 179.9:
        raise AreaError("Areas can't cross the 180° line.")
    km2 = size_km2(ring)
    if km2 > most:
        raise AreaError(f"That's {km2 / 2.59:,.0f} square miles. The most at one time is about 1,000." + (" Draw a box around part of it." if park else ""))
    if (e - w) * math.cos(math.radians((s + n) / 2)) * (n - s) * 111.32 ** 2 > MAX_BOX_KM2:
        raise AreaError("This area is spread too far apart to do at one time. Draw a box around one part of it.")
    if km2 < .0004:
        raise AreaError("That area is too small. Draw a box at least 70 feet across.")
    if detail not in DETAIL:
        raise AreaError("Unknown detail setting.")
    if mode == "map":                                      # nothing is scored, so there are no spots, targets or times
        return {"mode": mode, "km2": km2, "spacing_m": None, "nx": 0, "ny": 0, "points": 0, "targets": [], "missing": [], "skip": [], "cores": workers(),
                "mhz": mhz, "band": band, "height_ft": height_ft, "detail": detail, "ring": ring, "park": park, "seconds": None, "times": None, "finer": None}
    T, missing = targets((s + n) / 2, (w + e) / 2, band, wanted)
    if not T:
        raise AreaError("There's no signal data from here to the places you picked on this band. Pick another place or band.")
    cores, ms, times = workers(), speed(), {}
    for x in DETAIL:                                       # how long each choice would take, for the page
        g = grid(ring, x)
        k = int(inside(ring, g[3], g[4]).sum())
        times[x] = {"points": k, "seconds": [round(14 + k * directions(T) * v / 1000 / cores) for v in ms]}
        if x == detail:
            sp, nx, ny = g[:3]
    k = times[detail]["points"]
    if k == 0:
        raise AreaError("That area is too thin to analyze. Draw a wider one.")
    return {"mode": mode, "km2": km2, "spacing_m": sp, "nx": nx, "ny": ny, "points": k, "targets": T, "missing": missing, "skip": [x for x in wanted if x not in [t["id"] for t in T]], "cores": cores,
            "mhz": mhz, "band": band, "height_ft": height_ft, "detail": detail, "ring": ring, "park": park,
            "seconds": times[detail]["seconds"], "times": times,
            "finer": ground.sharp_here((s + n) / 2, (w + e) / 2) if detail == SHARP else None}


def workers():
    """Cores to use: HFTA_AREA_CORES if set, else all this program may use."""
    n = int(os.environ.get("HFTA_AREA_CORES") or 0)
    return n if n > 0 else len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1


@lru_cache(maxsize=1)
def _trial():
    """Milliseconds for one engine run on this computer, on gentle and on mountainous made-up ground."""
    lib = ctypes.CDLL(library())
    lib.many.restype = None
    x, out = np.arange(len(DIST)), []
    eps, sigma = engine.SOIL_TYPES["Average"]
    for size in (4, 120):
        rng = np.random.default_rng(1)
        P = np.array([200 + size * sum(np.sin(x / rng.uniform(3, 25) + rng.uniform(0, 6)) for _ in range(5)) for _ in range(40)])
        P, g = np.ascontiguousarray(P * engine.FT_PER_M, float), np.zeros((len(P), 140))
        p, d = lambda a: a.ctypes.data_as(ctypes.c_void_p), ctypes.c_double
        t = time.perf_counter()
        lib.many(len(P), P.shape[1], p(P), d(STEP_M * engine.FT_PER_M), d(30), d(14.2), d(eps), d(sigma), p(g))
        out.append(1000 * (time.perf_counter() - t) / len(P))
    return 1.25 * min(out), 1.25 * max(out)                # slower with every core busy, and the slices of ground have to be cut


# speed3.json: the engine got more than twice as fast after 0.9.9 and again after 0.9.12, so what was learned before no longer counts
def speed():
    """Milliseconds for one engine run on one core, on easy and on mountainous ground, from this computer's own runs once there are some."""
    try:
        v = sorted(json.loads((SAVED / "speed3.json").read_text()))
    except (OSError, ValueError):
        v = []
    if len(v) > 2:
        return v[0], v[-1]
    lo, hi = _trial()
    return min([lo, *v]), max([hi, *v])


def _learn(ms):
    try:
        v = json.loads((SAVED / "speed3.json").read_text())
    except (OSError, ValueError):
        v = []
    _write(SAVED / "speed3.json", json.dumps([*v, round(ms, 3)][-20:]))


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


# ------------------------------------------------------------------ the work, in processes of its own
_W = {}


def _leave_with(app):
    app.join()
    os._exit(1)


def _start(folder):
    """Set up one worker. The heights are shared: every worker maps the same file."""
    app = multiprocessing.parent_process()
    if app:                                                # closing the app's window must not leave its workers running
        threading.Thread(target=_leave_with, args=(app,), daemon=True).start()
    try:                                                   # stay out of the way of whatever else the computer is doing
        if os.name == "nt":
            k = ctypes.WinDLL("kernel32")
            k.GetCurrentProcess.restype, k.SetPriorityClass.argtypes = ctypes.c_void_p, (ctypes.c_void_p, ctypes.c_ulong)
            k.SetPriorityClass(k.GetCurrentProcess(), 0x4000)      # below normal
        else:
            os.nice(10)
    except (AttributeError, OSError):
        pass
    a = json.loads(Path(folder, "job.json").read_text())
    lib = ctypes.CDLL(a["lib"])
    lib.many.restype = None
    if Path(folder, "z.npy").exists():                     # SOTA mode has a file for each summit instead
        a["z"] = np.load(Path(folder, "z.npy"), mmap_mode="r")
    _W.update(a, clib=lib)
    _W["flat"] = {e: _flat(e, a["targets"]) for e in (_quick, _original)}


def _flat(run, T):
    """The same over flat ground, for every heading of every target."""
    g = run(np.full((1, len(DIST)), 100.0))[0]
    return [[_fom(g, x["pct"]) for x in ways(t)] for t in T]


def work(spots, directions):
    """What a run adds up to: strips of land looked at, heights read along them and signal strengths worked out."""
    paths = spots * directions
    return {"paths": paths, "heights": paths * len(DIST), "strengths": paths * ANGLES}


def _profiles(lat, lon, deg):
    """Heights (m) along the bearing for arrays of places."""
    la, d, br = np.radians(lat)[:, None], DIST[None] / R_EARTH, math.radians(deg)
    p2 = np.arcsin(np.sin(la) * np.cos(d) + np.cos(la) * np.sin(d) * math.cos(br))
    l2 = np.radians(lon)[:, None] + np.arctan2(math.sin(br) * np.sin(d) * np.cos(la), np.cos(d) - np.sin(la) * np.sin(p2))
    return ground.heights(_W["z"], _W["x0"], _W["y0"], np.degrees(p2), np.degrees(l2), _W["px"])


def _quick(P):
    """Gains (dB, 140 angles a row) from the C port."""
    c, d = ctypes, ctypes.c_double
    P = np.ascontiguousarray(np.float32(np.asarray(P) * engine.FT_PER_M), float)
    out = np.zeros((len(P), ANGLES))
    p = lambda a: a.ctypes.data_as(c.c_void_p)
    eps, sigma = engine.SOIL_TYPES["Average"]
    _W["clib"].many(len(P), P.shape[1], p(P), d(STEP_M * engine.FT_PER_M), d(_W["height_ft"]), d(_W["mhz"]), d(eps), d(sigma), p(out))
    with np.errstate(divide="ignore", invalid="ignore"):
        return 10 * np.log10(out)


def _original(P):
    return np.array([engine.pattern(DIST * engine.FT_PER_M, p * engine.FT_PER_M, [_W["height_ft"]], [1], _W["mhz"]) for p in np.asarray(P)])


def _fom(g, pct):
    """Average strength over the arrival angles, 1 to 34°, as in aoa.figure_of_merit but for many patterns at once."""
    n = min(aoa.FOM_MAX_DEG, len(pct))
    v = 10 ** (np.nan_to_num(np.asarray(g)[..., np.arange(n) * 4 + 3], nan=-99, neginf=-99) / 10) * np.asarray(pct)[:n]
    return 10 * np.log10(v.sum(-1) + 1e-12)


def _score(lat, lon, run):
    """dB over flat ground, one row per target."""
    T, G = _W["targets"], {}
    for deg in {x["deg"] for t in T for x in ways(t)}:
        G[deg] = run(_profiles(lat, lon, deg))
    return np.array([sum(x["share"] * np.maximum(_fom(G[x["deg"]], x["pct"]) - f, BLOCKED) for x, f in zip(ways(t), F))
                     for t, F in zip(T, _W["flat"][run])])


def _chunk(k, lat, lon):
    v = _score(lat, lon, _quick)
    return k, v.mean(0), v


def _final(k, lat, lon, run=None):
    """A leader on the original engine, unless told another: five points 20 m apart, highest and lowest dropped, for each target."""
    dy = 20 / 111320
    dx = dy / math.cos(math.radians(lat))
    A = np.array([(lat + a * dy, lon + b * dx) for a, b in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))])
    v = np.sort(_score(A[:, 0], A[:, 1], run or _original), 1)[:, 1:4].mean(1)
    return k, v.tolist()


def _nearly(k, lat, lon):
    """The same on the C port, which is quick enough for the leaders toward every single target."""
    return _final(k, lat, lon, _quick)


_spot_lock = threading.Lock()


def spot(d, lat, lon, run=None):
    """Any place in or beside a finished area, scored the way its best and worst spots were. Runs in this process, one at a time.

    run: _original, unless told to use _quick."""
    run = run or _original
    w, s, e, n = d["bounds"]
    if not (s - .1 * (n - s) <= lat <= n + .1 * (n - s) and w - .1 * (e - w) <= lon <= e + .1 * (e - w)):
        raise AreaError("That place is outside this area.")
    ids = [t["id"] for t in d["targets"]]
    if not ids:
        raise AreaError("This is a 3D map without scores.")
    T, _ = targets((s + n) / 2, (w + e) / 2, d["band"], ids)
    if [t["id"] for t in T] != ids:
        raise AreaError("This area was made with an older version. Run it again to score more spots.")
    G = ground.Ground(lon, lat, lon, lat, sharp=bool(d.get("sharp")))
    at = np.array([lat]), np.array([lon])
    r, c = G.index(*at)
    if G.src[r, c][0] == ground.SEA or G.share((WATER,), *at, 0)[0] > 0:
        raise AreaError("That's water.")
    with _spot_lock:
        if "clib" not in _W:
            _W["clib"] = ctypes.CDLL(library())
            _W["clib"].many.restype = None
        _W.update(targets=T, height_ft=d["height_ft"], mhz=d["mhz"], **dict(zip(("z", "x0", "y0", "px"), G.grid())))
        _W["flat"] = {run: _flat(run, T)}
        _, v = _final(0, lat, lon, run)
    source = ground.ORDER[G.src[r, c][0]]
    trees = float(G.share(TREES, *at, 500)[0]) if G.cover_ok else 1.0
    return {"lat": round(lat, 6), "lon": round(lon, 6), "db": round(sum(v) / len(T), 1), "each": {i: round(x, 1) for i, x in zip(ids, v)},
            "ground_ft": round(float(G.at(*at)[0]) * engine.FT_PER_M),
            "source": source, "off_db": error_db(ground.SOURCES[source]["kind"], trees, len(T) < 3)}


def spots(d, places):
    """Several places at once on the quick engine, like the leaders toward each target. Places in the water are left out."""
    out = []
    for lat, lon in places:
        try:
            out.append(spot(d, lat, lon, _quick))
        except AreaError as e:
            if "water" not in str(e):
                raise
    return out


def salt_near(d, lat, lon):
    """What salt water does for a vertical at a place in a finished area (salt.py), or None. Not part of any score."""
    w, s, e, n = d["bounds"]
    T, _ = targets((s + n) / 2, (w + e) / 2, d["band"], [t["id"] for t in d["targets"] if t["id"] != cities.KEY])
    G = ground.Ground(lon, lat, lon, lat, pad=100)
    high = float(ground.heights(G.z, G.x0, G.y0, np.array([lat]), np.array([lon]))[0]) * engine.FT_PER_M
    flat = engine.pattern(DIST * engine.FT_PER_M, np.full(len(DIST), 100.0), [d["height_ft"]], [1], d["mhz"])
    return salt.near(lat, lon, high, d["band"], d["mhz"], T, np.asarray(flat)[np.arange(34) * 4 + 3])


def shore(d, places):
    """The best of these places for a vertical beside salt water: {target, "" for all: [latitude, longitude, dB it's ahead of the dipole]}."""
    lat, lon = np.array(places).T
    w, s, e, n = d["bounds"]
    T, _ = targets((s + n) / 2, (w + e) / 2, d["band"], [t["id"] for t in d["targets"] if t["id"] != cities.KEY])
    at = [(float(lat[i]), float(lon[i])) for i in salt.shore((lat, lon), sorted({round(t["deg"] / 10) * 10 % 360 for t in T}), d["mhz"])]
    with ThreadPoolExecutor(5) as pool:
        got = [(p, q["each"]) for p, q in zip(at, pool.map(lambda p: salt_near(d, *p), at)) if q and q.get("each") and q["ft"]]      # 0 ft: on the water's side of its edge
    out = {}
    for k in ["", *(t["id"] for t in d["targets"] if t["id"] != cities.KEY)] if got else []:
        up = lambda e, i: e[k][i] if k else sum(v[i] for v in e.values()) / len(e)
        p, e = max(got, key=lambda q: up(q[1], 1))
        if up(e, 0) >= 1:                                  # the water has to do something for it
            out[k] = [*p, round(up(e, 1), 1)]
    return out


# ------------------------------------------------------------------ jobs
def order(nx, ny):
    """Points in an order that fills the map evenly: every 8th point of every 8th row first, then the gaps."""
    r, c = np.divmod(np.arange(nx * ny), nx)
    level = np.full(nx * ny, 3)
    for k, s in ((2, 2), (1, 4), (0, 8)):
        level[(r % s == 0) & (c % s == 0)] = k
    return np.argsort(level, kind="stable")


def pick(score, lat, lon, n, apart, sign):
    """The n highest (sign 1) or lowest (-1) places that are at least apart meters from each other."""
    out = []
    s = np.where(np.isnan(score), -np.inf, sign * score)
    for i in np.argsort(-s):
        if not np.isfinite(s[i]) or len(out) == n:
            break
        k = 111320 * math.cos(math.radians(lat[i]))
        if all(math.hypot((lat[i] - lat[j]) * 111320, (lon[i] - lon[j]) * k) >= apart for j in out):
            out.append(int(i))
    return out


def error_db(kind, share, one):
    """dB that 9 in 10 spots were within on this kind of elevation, or None where it is measured bare ground."""
    return next(e[2 if one else 1] for e in OFF[kind] if share < e[0]) if kind in OFF else None


class Job:
    """One area being worked on. state() is what the page shows, at any time."""

    def __init__(self, plan, name=""):
        self.id = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)
        self.plan, self.name = plan, name
        self.status, self.message, self.done, self.error = "running", "Getting the elevation", 0, None
        self.score = self.each = None                      # the average, and toward each target in tenths of a dB
        self.stop, self.lock = threading.Event(), threading.Lock()
        self.started, self.took, self.result = time.time(), None, {}
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def _run(self):
        try:
            (self._map if self.plan["mode"] == "map" else self._work)()
            end = "stopped" if self.stop.is_set() else "done"
        except Exception as e:                             # the page must hear about it, whatever it was
            if self.stop.is_set() or isinstance(e, ground.Stopped):
                end = "stopped"
            else:
                end, self.error = "failed", str(e) if isinstance(e, (AreaError, ground.NotReached)) else f"Something went wrong: {type(e).__name__}: {str(e)[:300]}"
        self.took = round(time.time() - self.started, 1)
        if end == "done":
            try:
                SAVED.mkdir(parents=True, exist_ok=True)   # not there yet on a computer's first run
                if self.each is not None:
                    _file(self.id).with_suffix(".bin").write_bytes(self.each.tobytes())
                save({**self.state(), "status": end})
            except OSError as e:
                self.message = f"Finished, but it couldn't be saved: {e}"
        self.status = end                                  # last: the page asks for the saved files as soon as it hears this

    def _map(self):
        """Only the land, for the 3D map: gets the elevation its view will ask for (it stays on this computer) and says where it's from."""
        ring = self.plan["ring"]
        w, s, e, n = _margin(bounds(ring))
        wide = max((e - w) * math.cos(math.radians((s + n) / 2)), n - s) * 111.32
        tell = lambda a, b: setattr(self, "message", f"Getting the elevation, part {a} of {b}")
        G = None
        if wide <= SHARP_KM and ground.sharp_here((s + n) / 2, (w + e) / 2):
            try:
                G = ground.Ground(w, s, e, n, pad=200, progress=tell, sharp=True, stop=self.stop.is_set)
            except ground.NotReached:                      # the coarser map will do for a picture
                pass
        G = G or ground.Ground(w, s, e, n, pad=200, progress=tell, stop=self.stop.is_set)
        w, s, e, n = bounds(ring)
        lat, lon = (a.ravel() for a in np.meshgrid(np.linspace(s, n, 200), np.linspace(w, e, 200), indexing="ij"))
        use = inside(ring, lat, lon)
        if not use.any():                                  # thinner than these points are apart
            use[:] = True
        r, c = G.index(lat[use], lon[use])
        src, z = G.src[r, c], G.at(lat[use], lon[use])
        with self.lock:
            self.result["sources"] = [{"id": k, **ground.SOURCES[k], "share": round(float((src == i).mean()), 3)} for i, k in enumerate(ground.ORDER) if (src == i).any()]
            self.result["ground_ft"] = {"low": round(float(z.min()) * engine.FT_PER_M), "high": round(float(z.max()) * engine.FT_PER_M)}
            if G.fine is not None:
                self.result["sharp"] = round(float(G.sharp[r * ground.SHARP + 1, c * ground.SHARP + 1].mean()), 3)

    def _work(self):
        p, T = self.plan, self.plan["targets"]
        w, s, e, n = p.get("part") or bounds(p["ring"])
        G = ground.Ground(w, s, e, n, progress=lambda a, b: setattr(self, "message", f"Getting the elevation, part {a} of {b}"),
                          sharp=p["detail"] == SHARP or p.get("sharp", False), stop=self.stop.is_set)
        if self.stop.is_set():
            return
        if p.get("part"):                                  # some of a grid that lies over the whole area
            sp, nx, ny = p["spacing_m"], p["nx"], p["ny"]
            lat, lon = places_on(bounds(p["ring"]), nx, ny)
            use = p["use"]
        else:
            sp, nx, ny, lat, lon = grid(p["ring"], p["detail"])
            use = inside(p["ring"], lat, lon)
        use = use & (G.share((WATER,), lat, lon, 0) == 0)
        r, c = G.index(lat, lon)
        use &= G.src[r, c] != ground.SEA
        if not use.any():
            raise AreaError("That area is all water.")
        kinds = {k: float((G.src[r, c][use] == i).mean()) for i, k in enumerate(ground.ORDER)}
        kinds = {k: v for k, v in kinds.items() if v > 0}
        with self.lock:
            self.score = np.full(nx * ny, np.nan)
            self.result["sources"] = [{"id": k, **ground.SOURCES[k], "share": round(v, 3)} for k, v in kinds.items()]
            if G.fine is not None:                         # the part of the area with finer elevation
                self.result["sharp"] = round(float(G.sharp[r * ground.SHARP + 1, c * ground.SHARP + 1][use].mean()), 3)
            self.result["skipped"] = {ground.SOURCES[k]["name"]: v for k, v in G.failed.items()}
        todo = order(nx, ny)
        todo = todo[use[todo]]
        self.plan["points"] = len(todo)
        self.message = "Scoring spots"
        each = np.full((len(T), nx * ny), np.nan, np.float32)
        folder = tempfile.mkdtemp(prefix="hfta-area-")
        # fresh processes, not copies of this one: the web server's threads don't survive being copied
        pool = ProcessPoolExecutor(p["cores"], mp_context=multiprocessing.get_context("spawn"), initializer=_start, initargs=(folder,))
        try:
            z, x0, y0, px = G.grid()
            with self.lock:
                self.result["ground"] = {"points": int(z.size), "apart_m": round(111320 / px)}
            np.save(Path(folder, "z.npy"), z)
            Path(folder, "job.json").write_text(json.dumps({"lib": library(), "x0": x0, "y0": y0, "px": px, "targets": T,
                                                            "height_ft": p["height_ft"], "mhz": p["mhz"]}))
            parts = [todo[i:i + CHUNK] for i in range(0, len(todo), CHUNK)]
            waiting, k, began = set(), 0, None
            while (waiting or k < len(parts)) and not self.stop.is_set():
                while k < len(parts) and len(waiting) < 3 * p["cores"]:
                    waiting.add(pool.submit(_chunk, k, lat[parts[k]], lon[parts[k]]))
                    k += 1
                ready, waiting = wait(waiting, timeout=.5, return_when=FIRST_COMPLETED)
                for f in ready:
                    j, mean, v = f.result()
                    began = began or time.time()           # the first result, once every worker has started
                    each[:, parts[j]] = v
                    with self.lock:
                        self.score[parts[j]] = mean
                        self.done += len(parts[j])
            if self.stop.is_set():
                return
            if len(parts) > 8 * p["cores"]:                # long enough to say something about the next one
                _learn(1000 * (time.time() - began) * p["cores"] / len(todo) / directions(T))
            self.message = "Checking the leaders on the original engine"
            apart = max(60.0, 2.5 * sp)
            picks = {1: pick(self.score, lat, lon, LEADERS, apart, 1), -1: pick(self.score, lat, lon, ENDED, apart, -1)}
            jobs = [pool.submit(_final, i, float(lat[i]), float(lon[i])) for i in dict.fromkeys(picks[1] + picks[-1])]
            final = {}
            self.result["checked"] = len(jobs)
            for f in jobs:
                while not self.stop.is_set() and not f.done():
                    wait([f], timeout=.5)
                if self.stop.is_set():
                    return
                i, v = f.result()
                final[i] = v
            tops = [{1: pick(e, lat, lon, SHOWN, apart, 1), -1: pick(e, lat, lon, ENDED, apart, -1)} for e in each] if len(T) > 1 else []
            more = [pool.submit(_nearly, i, float(lat[i]), float(lon[i])) for i in {i for q in tops for i in q[1] + q[-1]} - set(final)]
            for f in more:
                i, v = f.result()
                final[i] = v
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
            shutil.rmtree(folder, ignore_errors=True)
        trees = G.share(TREES, lat, lon, 500) if G.cover_ok else None
        kind = [ground.SOURCES[ground.ORDER[k]]["kind"] if k < len(ground.ORDER) else "" for k in G.src[r, c]]

        def off(i):
            """dB this score could be off because of the elevation, or None for measured bare ground."""
            return error_db(kind[i], 1.0 if trees is None else trees[i], len(T) < 3)

        def spot(i):
            return {"lat": round(float(lat[i]), 6), "lon": round(float(lon[i]), 6), "db": round(sum(final[i]) / len(T), 1),
                    "each": {t["id"]: round(v, 1) for t, v in zip(T, final[i])}, "ground_ft": round(float(G.at(lat[i:i + 1], lon[i:i + 1])[0]) * engine.FT_PER_M),
                    "source": ground.ORDER[G.src[r[i], c[i]]], "off_db": off(i)}
        best = sorted(picks[1], key=lambda i: -sum(final[i]))[:SHOWN]
        worst = [i for i in sorted(picks[-1], key=lambda i: sum(final[i])) if i not in best]
        by = {}                                            # the same toward each target alone
        for k, (t, q) in enumerate(zip(T, tops)):
            top = sorted(q[1], key=lambda i: -final[i][k])
            by[t["id"]] = {"best": [spot(i) for i in top], "worst": [spot(i) for i in sorted(q[-1], key=lambda i: final[i][k]) if i not in top]}
        self.each = np.where(np.isnan(each), NONE, np.clip(np.nan_to_num(each) * 10, -127, 127).round()).astype(np.int8)
        v = self.score[use]
        with self.lock:
            self.result.update(best=[spot(i) for i in best], worst=[spot(i) for i in worst], by=by, cover=G.cover_ok,
                               spread={"low": round(float(np.percentile(v, 5)), 1), "middle": round(float(np.median(v)), 1),
                                       "high": round(float(np.percentile(v, 95)), 1)})
            for k in OFF:                                  # the worse kind first; the page shows one warning
                at = [i for i in todo if kind[i] == k]
                if at:
                    self.result["warning"] = {"kind": k, "share": round(len(at) / len(todo), 3),
                                              "off_db": round(float(np.percentile([off(i) for i in at], 90)), 1),
                                              "trees": None if trees is None else round(float(trees[at].mean()), 2)}
                    break

    def state(self, cells=True):
        with self.lock:
            p = self.plan
            out = {"id": self.id, "name": self.name, "status": self.status, "message": self.message, "error": self.error,
                   "done": self.done, "points": p["points"], "seconds": self.took or round(time.time() - self.started, 1),
                   "made": int(self.started), "version": MODEL_VERSION, "bounds": bounds(p["ring"]),
                   **{k: p[k] for k in ("mode", "ring", "park", "km2", "spacing_m", "nx", "ny", "band", "mhz", "height_ft", "detail", "missing", "cores")},
                   "work": work(self.done, directions(p["targets"])),
                   "targets": [_shown(t) for t in p["targets"]], **self.result}
            if cells and self.score is not None:           # tenths of a dB, null where nothing is scored
                out["cells"] = [None if math.isnan(v) else round(v * 10) for v in self.score.tolist()]
            return out


# ------------------------------------------------------------------ finished areas on disk
ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{6}")


def _file(key):
    if not ID.fullmatch(key):
        raise AreaError("No such area.")
    return SAVED / f"{key}.json"


def save(state):
    _write(_file(state["id"]), json.dumps(state, separators=(",", ":")))


def load(key):
    try:
        d = json.loads(_file(key).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise AreaError("No such area.")
    d.setdefault("mode", "full")                           # areas saved before there was a choice
    d.setdefault("work", work(d["points"], len(d["targets"])))      # areas saved before this was counted
    return d


def _margin(box):
    """The edges of the 3D view: a little land around the area."""
    w, s, e, n = box
    mx, my = .08 * (e - w), .08 * (n - s)
    return w - mx, s - my, e + mx, n + my


def heights(d, most=1000, box=None):
    """Elevation (m) for the 3D view of a finished area: edges with a margin, columns, rows and the heights from the north-west.

    box: other edges, for the square block of a 3D print. They have to go around the middle of the area.
    """
    w, s, e, n = d["bounds"]
    if box:
        x, y = (w + e) / 2, (s + n) / 2
        w, s, e, n = box
        if not (-180 <= w < x < e <= 180 and -85 <= s < y < n <= 85):
            raise AreaError("That's not around this area.")
        if max((e - w) * math.cos(math.radians(y)), n - s) * 111.32 > BLOCK_KM:
            raise AreaError("This area is too long and thin for a square 3D print.")
    else:
        w, s, e, n = _margin((w, s, e, n))
    k = math.cos(math.radians((s + n) / 2))
    wide, high = (e - w) * 111320 * k, (n - s) * 111320
    sharp = bool(d.get("sharp")) and max(wide, high) / most < 30       # the finer map wouldn't show in a view coarser than the usual one
    step = max(max(wide, high) / most, min(30.0 / ground.SHARP if sharp else 30.0, min(wide, high) / 60))      # as fine as the source, though a small area gets a smooth surface
    nx, ny = max(2, round(wide / step) + 1), max(2, round(high / step) + 1)
    if ground.blocks(w, s, e, n) > ROUGH:
        return (w, s, e, n), nx, ny, ground.rough(w, s, e, n, nx, ny).astype("<f4")
    G = ground.Ground(w, s, e, n, pad=200, sharp=sharp)
    lon, lat = np.meshgrid(np.linspace(w, e, nx), np.linspace(n, s, ny))
    return (w, s, e, n), nx, ny, G.at(lat, lon).astype("<f4")


def toward(key):
    """The scores toward each target: tenths of a dB, one signed byte each, NONE for no score, target by target from the north-west."""
    try:
        return _file(key).with_suffix(".bin").read_bytes()
    except OSError:
        raise AreaError("This area was made with an older version. Run it again to color it by one target.")


def forget(key):
    _file(key).unlink(missing_ok=True)
    for more in (".bin", ".fine"):
        _file(key).with_suffix(more).unlink(missing_ok=True)
    _note(key, None)


# What the saved areas are called: {id: {"label": the person's own name for it, "place": where it is}}, beside them on disk.
_names_lock, _placing = threading.Lock(), threading.Lock()
_place_after = 0.0


def _names():
    try:
        d = json.loads((SAVED / "names.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _note(key, new):
    """Keep something about an area's name; None forgets it."""
    with _names_lock:
        d = _names()
        if new is None and key not in d:
            return
        if new is None:
            del d[key]
        else:
            d[key] = {**d.get(key, {}), **new}
        _write(SAVED / "names.json", json.dumps(d, ensure_ascii=False))


def rename(key, label):
    """The person's own name for a finished area; an empty one brings back the name it came with."""
    if not _file(key).exists():
        raise AreaError("No such area.")
    _note(key, {"label": " ".join(label.split())})


def find_places(areas):
    """Look up where the areas without a name are, in the background and one a second, as the free map service asks."""
    global _place_after
    todo = [a for a in areas if a["naming"]]
    if not todo or time.time() < _place_after or not _placing.acquire(blocking=False):
        return

    def work():
        global _place_after
        try:
            for a in todo:
                place = places.near(a["bounds"])
                if _file(a["id"]).exists():                # it may be deleted by now
                    _note(a["id"], {"place": place})
                time.sleep(1.1)
        except Exception:                                  # no connection or a busy service: the size stands in, and it's asked again later
            _place_after = time.time() + 300
        finally:
            _placing.release()
    threading.Thread(target=work, daemon=True).start()


def saved():
    """The finished areas, newest first, without their maps. title: what to call it, "" for nothing yet; naming: its place isn't known yet."""
    out, names = [], _names()
    for f in sorted(SAVED.glob("*.json"), reverse=True):
        if not ID.fullmatch(f.stem):
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            own = names.get(f.stem, {})
            out.append({k: d[k] for k in ("id", "name", "made", "km2", "band", "height_ft", "bounds")}
                       | {"title": own.get("label") or d["name"] or own.get("place") or "", "naming": not (own.get("label") or d["name"] or "place" in own)}
                       | {"mode": d.get("mode", "full"), "best": d["best"][0]["db"] if d.get("best") else None})
        except (OSError, ValueError, KeyError):
            continue
    return out
