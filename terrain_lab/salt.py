"""What salt water near one place does for a vertical antenna, and in which directions.

A vertical over soil loses its low angles, below what is called the pseudo-Brewster angle (about 15 degrees on 20 m). Salt
water brings that angle under 1 degree, but only on headings that cross the water, and only if it starts close to the antenna.

This is a separate estimate and never part of a score. The sums are the ones POTA Terrain uses for its park notes
(https://github.com/K5OHY/pota-terrain, scoring/salt.py): the field at an antenna near the surface, solved step by step along
each heading over flat ground whose surface is soil or salt water. It has not been checked against on-air tests.

Water is ESA WorldCover's, 10 m. It counts as salt where it joins the sea (data/sea.npz) within about 12 km, without passing
through anything narrower than about 90 m, so most rivers are left out. The lower end of a wide river can be fresher than this
assumes; brackish water down to about 5 parts per thousand does nearly as much as the sea."""

import math
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import engine, ground

# dBi at 0, 2, 4 ... 36 degrees over average ground: a quarter-wave vertical, its base at 4 ft, with 2 raised radials (NEC, from
# https://github.com/K5OHY/antenna-bench). The bands without a row have no estimate.
VERTICAL = {
    "40m": [-30, -13.3, -8.4, -5.9, -4.3, -3.2, -2.4, -1.9, -1.5, -1.2, -1.0, -0.9, -0.8, -0.8, -0.8, -0.9, -1.0, -1.2, -1.4],
    "30m": [-30, -13.3, -8.4, -5.8, -4.2, -3.1, -2.3, -1.7, -1.3, -1.0, -0.8, -0.7, -0.6, -0.6, -0.6, -0.7, -0.8, -1.0, -1.2],
    "20m": [-30, -13.1, -8.1, -5.5, -3.9, -2.8, -2.0, -1.4, -1.0, -0.7, -0.5, -0.4, -0.3, -0.3, -0.4, -0.5, -0.6, -0.8, -1.0],
    "17m": [-30, -12.8, -7.8, -5.2, -3.6, -2.5, -1.7, -1.1, -0.7, -0.4, -0.2, -0.1, -0.1, -0.1, -0.1, -0.2, -0.4, -0.6, -0.8],
    "15m": [-30, -12.6, -7.6, -5.0, -3.4, -2.3, -1.5, -0.9, -0.5, -0.2, -0.1, 0.1, 0.1, 0.1, 0.0, -0.1, -0.3, -0.5, -0.7],
    "12m": [-30, -12.4, -7.4, -4.8, -3.1, -2.0, -1.3, -0.7, -0.3, 0.0, 0.1, 0.2, 0.2, 0.2, 0.1, 0.0, -0.2, -0.4, -0.7],
    "10m": [-30, -12.2, -7.2, -4.6, -3.0, -1.9, -1.1, -0.5, -0.1, 0.1, 0.3, 0.4, 0.4, 0.3, 0.2, 0.1, -0.1, -0.4, -0.7],
}
CELL = 10.0                                     # meters between looks at the water map
N = 568                                         # steps along a heading, a quarter wave each
HELP = 3.0                                      # dB at 5 degrees that the water has to add on some heading to be worth a note
ELEV = np.array([1, 2, 3, 4, 6, 8, 10, 13, 16, 20, 25, 30, 34])
FAR_KM, WIDE = 12.0, 30.0                       # how far to follow the water back to the sea, and the cells (m) for that


# ------------------------------------------------------------------ the water
@lru_cache(maxsize=1)
def _sea():
    with np.load(Path(__file__).resolve().parent / "data" / "sea.npz") as z:
        return np.unpackbits(z["bits"]).reshape(z["shape"]).astype(bool)


def _water(lat, lon, half_m, cell):
    """Water on a square grid of cells around a place, row 0 in the north, and the latitudes and longitudes of its cells."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.windows import from_bounds
    n = round(half_m / cell)
    dy, dx = cell / 111320, cell / 111320 / math.cos(math.radians(lat))
    la, lo = lat - np.arange(-n, n + 1) * dy, lon + np.arange(-n, n + 1) * dx
    out = np.ones((len(la), len(lo)), bool)                # no map there means open sea
    for a in range(math.floor(la[-1] / 3) * 3, math.floor(la[0] / 3) * 3 + 1, 3):
        for o in range(math.floor(lo[0] / 3) * 3, math.floor(lo[-1] / 3) * 3 + 1, 3):
            u = ground.COVER.format(f"{'N' if a >= 0 else 'S'}{abs(a):02d}{'E' if o >= 0 else 'W'}{abs(o):03d}")
            r, c = np.flatnonzero((la >= a) & (la < a + 3)), np.flatnonzero((lo >= o) & (lo < o + 3))
            if not len(r) or not len(c) or not ground._there(u):
                continue
            with rasterio.Env(**ground.GDAL), ground._open(u) as d:
                box = lo[c[0]] - dx / 2, la[r[-1]] - dy / 2, lo[c[-1]] + dx / 2, la[r[0]] + dy / 2
                v = d.read(1, window=from_bounds(*box, d.transform), out_shape=(len(r), len(c)), boundless=True, fill_value=0,
                           resampling=Resampling.nearest if cell <= CELL else Resampling.mode)
            out[r[0]:r[-1] + 1, c[0]:c[-1] + 1] = (v == 80) | (v == 0)
    return out, la, lo


def _grow(m):
    p = np.pad(m, 1)
    out = p.copy()
    for a, b in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        out |= np.roll(p, (a, b), (0, 1))
    return out[1:-1, 1:-1]


def _shrink(m):
    return ~_grow(~m)


@lru_cache(maxsize=8)
def _joined(la9, lo9):
    """Water that joins the sea around a spot in 1/9 degree steps, on a coarse grid, and its edges; None far from the sea."""
    lat, lon = la9 / 9, lo9 / 9
    half = FAR_KM * 1000 + 13000                           # the steps are up to 12.4 km apart
    k = half / 111320
    kx = k / math.cos(math.radians(lat))
    r = np.clip(((90 - np.linspace(lat + k, lat - k, 60)) * 50).astype(int), 0, 8999)
    c = ((np.linspace(lon - kx, lon + kx, 60) + 180) * 50).astype(int) % 18000
    if not _sea()[np.ix_(r, c)].any():
        return None
    w, la, lo = _water(lat, lon, half, WIDE)
    sea = _sea()[np.ix_(np.clip(((90 - la) * 50).astype(int), 0, 8999), ((lo + 180) * 50).astype(int) % 18000)]
    way = _grow(_shrink(w)) & w                            # drop water too narrow to follow
    got = sea & way
    for _ in range(3 * len(la)):
        new = _grow(got) & way
        if (new == got).all():
            break
        got = new
    return _grow(_grow(got)) & _grow(w), la, lo


def salt_map(lat, lon, half_m):
    """Salt water on CELL-sized cells around a place, or None if there is none."""
    j = _joined(round(lat * 9), round(lon * 9))
    if j is None:
        return None
    wide, la, lo = j
    row = lambda v: np.clip(np.rint((la[0] - v) / (la[0] - la[1])).astype(int), 0, len(la) - 1)
    col = lambda v: np.clip(np.rint((v - lo[0]) / (lo[1] - lo[0])).astype(int), 0, len(lo) - 1)
    k, kx = half_m / 111320, half_m / 111320 / math.cos(math.radians(lat))
    if not wide[row(lat + k):row(lat - k) + 1, col(lon - kx):col(lon + kx) + 1].any():
        return None                                        # saves reading the fine map
    m, a, o = _water(lat, lon, half_m, CELL)
    m &= wide[np.ix_(row(a), col(o))]
    return m if m.any() else None


def _headings(m, y, x, degs, lam, far):
    """Shares of salt water (headings, steps) along these headings from row y, column x of a CELL-sized map, for the first `far` steps."""
    out = (np.arange(far) + .5) * lam / 4
    a = np.radians(np.asarray(degs, float))[:, None, None]
    off = np.linspace(-1, 1, 5)[None, None] * np.minimum(.5 * np.sqrt(lam * out), 120 * lam / 21.1)[None, :, None]
    c = np.rint(x + (out[None, :, None] * np.sin(a) + off * np.cos(a)) / CELL).astype(int)
    r = np.rint(y - (out[None, :, None] * np.cos(a) - off * np.sin(a)) / CELL).astype(int)
    return m[np.clip(r, 0, m.shape[0] - 1), np.clip(c, 0, m.shape[1] - 1)].mean(2)


def shore(places, degs=range(0, 360, 45), mhz=14.2, each=3, most=16):
    """The numbers of the dry places closest behind salt water toward each heading, the best first and spread out.
    places: arrays of latitudes and longitudes. As in POTA Terrain, what is close counts most: 1 / sqrt(distance + 5 m)."""
    lat, lon = (np.asarray(v, float) for v in places)
    lam = 299.792458 / mhz
    far = math.ceil(800 / (lam / 4))                       # 800 m tell which places are worth the full sum
    weight = 1 / np.sqrt((np.arange(far) + .5) * lam / 4 + 5)
    tiles = {}
    for i, k in enumerate(zip(np.rint(lat * 9).astype(int), np.rint(lon * 9).astype(int))):
        tiles.setdefault(k, []).append(i)
    use = sorted(tiles.items(), key=lambda q: -len(q[1]))[:16]      # each tile's water is one read
    with ThreadPoolExecutor(6) as pool:
        water = list(pool.map(lambda q: _joined(*q[0]), use))
    near = []                                              # (water around it, place), from the coarse map
    for (_, some), j in zip(use, water):
        if j is None:
            continue
        wide, la, lo = j
        r = np.clip(np.rint((la[0] - lat[some]) / (la[0] - la[1])).astype(int), 0, len(la) - 1)
        c = np.clip(np.rint((lon[some] - lo[0]) / (lo[1] - lo[0])).astype(int), 0, len(lo) - 1)
        n = 8                                              # cells of WIDE meters each way
        sums = np.pad(np.pad(wide, n).astype(np.int32).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        s = 2 * n + 1
        wet = sums[r + s, c + s] - sums[r, c + s] - sums[r + s, c] + sums[r, c]
        near += [(int(w), i) for w, i, ok in zip(wet, some, _grow(_grow(wide))[r, c]) if ok]
    if not near:
        return []
    # the fine map, one square of 1/30 degree at a time, the ones with the most places by the water first
    squares = {}
    for _, i in near:
        squares.setdefault((math.floor(lat[i] * 30), math.floor(lon[i] * 30)), []).append(i)
    squares = sorted(squares.items(), key=lambda q: -len(q[1]))[:24]

    def look(square):
        (a, o), some = square
        la0, lo0 = (a + .5) / 30, (o + .5) / 30
        m = salt_map(la0, lo0, 111320 / 60 + 950)
        if m is None:
            return []
        mid, kx = m.shape[0] // 2, 111320 * math.cos(math.radians(la0))
        some = np.array(some)
        y, x = np.rint(mid - (lat[some] - la0) * 111320 / CELL).astype(int), np.rint(mid + (lon[some] - lo0) * kx / CELL).astype(int)
        by = m.copy()
        for _ in range(4):
            by = _grow(by)
        ok = np.flatnonzero(by[y, x] & ~m[y, x])           # on dry land, about 40 m from the water at most
        ok = ok[np.linspace(0, len(ok) - 1, min(len(ok), 400)).astype(int)] if len(ok) else ok
        return [(some[k], _headings(m, y[k], x[k], degs, lam, far) @ weight) for k in ok]

    with ThreadPoolExecutor(6) as pool:
        got = [q for part in pool.map(look, squares) for q in part]
    if not got:
        return []
    worth, out = np.array([v for _, v in got]), []
    spread = lambda i, among: all(math.hypot(lat[i] - lat[j], (lon[i] - lon[j]) * math.cos(math.radians(lat[i]))) * 111320 > 250 for j in among)
    ranks = np.argsort(-worth, 0, kind="stable")
    picks = []
    for h in range(worth.shape[1]):                        # the best few for every heading, not near one another
        mine = []
        for k in ranks[:, h]:
            i = int(got[k][0])
            if spread(i, mine):
                mine.append(i)
                if len(mine) == each:
                    break
        picks.append(mine)
    for q in range(each):                                  # every heading's first choice before anyone's second
        for mine in picks:
            if q < len(mine) and mine[q] not in out and len(out) < most:
                out.append(mine[q])
    return out


# ------------------------------------------------------------------ the sums
def _impedance(soil, lam, th):
    e = soil[0] + 60j * lam * soil[1]
    return np.sqrt(e - np.cos(th) ** 2) / e


def gain(share, lam):
    """dB gained over all-soil ground at ELEV, for (headings, N) shares of salt water, nearest the antenna first."""
    step = lam / 4
    k = 2 * math.pi / lam
    th = np.radians(ELEV)[None]
    q = 1 - np.cos(th)
    s = share[:, ::-1, None]                               # the wave comes in from far away
    beyond = (share[:, -N // 6:].mean(1) > .5)[:, None]
    zl, zs = _impedance(engine.SOIL_TYPES["Average"], lam, th), _impedance(engine.SOIL_TYPES["Salt water"], lam, th)
    c = k / 2 * math.sqrt(2 / (math.pi * k)) * np.exp(-.25j * math.pi)
    full = np.sqrt(math.pi / (k * q)) * np.exp(.25j * math.pi)
    lag = np.arange(N)
    w = (2 * (np.sqrt(lag + 1) - np.sqrt(lag)) * math.sqrt(step))[:, None] * np.exp(1j * k * q * (lag[:, None] + .5) * step)
    z0 = np.where(beyond, zs, zl)
    u0 = 2 / (1 + c * z0 * full)
    tail = full - np.cumsum(w, 0)
    zu = np.empty((len(share), N, len(ELEV)), complex)
    u = u0
    for i in range(N):
        z = zl + (zs - zl) * s[:, i]
        past = np.einsum("pja,ja->pa", zu[:, :i], w[i:0:-1]) if i else 0
        u = (2 - c * z0 * u0 * tail[i] - c * past) / (1 + c * z * w[0])
        zu[:, i] = z * u
    return 20 * np.log10(np.abs(u) / np.abs(2 / (1 + c * zl * full)))


def _fom(db, pct):
    return 10 * math.log10((10 ** (np.asarray(db) / 10) * np.asarray(pct)[:34] / 100).sum() + 1e-12)


def near(lat, lon, high_ft, band, mhz, targets, dipole):
    """None if salt water isn't close enough to matter, {"high": True} if the place is too far above it to say, or
    {"ft", "gain", "each"}: feet to the water (0 at its edge), dB it adds to a vertical at 5 degrees on headings 0, 10 ... 350, and for each
    target [dB it adds, dB the vertical is then ahead of the dipole]. dipole: its gain in dBi at 1 to 34 degrees over flat ground."""
    if band not in VERTICAL:
        return None
    lam = 299.792458 / mhz
    size = lam / 21.1                                      # distances that matter grow with the wavelength; 1 on 20 m
    m = salt_map(lat, lon, N * lam / 4 + 150 * size)
    if m is None:
        return None
    mid = m.shape[0] // 2
    r, c = np.nonzero(m)
    d = float(np.hypot(r - mid, c - mid).min()) * CELL
    if d > 400 * size or not d and m[mid - 3:mid + 4, mid - 3:mid + 4].all():
        return None                                        # too far from the water, or out in it (a shore can be off by a few cells)
    if high_ft > 30 * size:
        return {"high": True}
    G = gain(_headings(m, mid, mid, range(0, 360, 10), lam, N), lam)
    five = [round(float(np.interp(5, ELEV, g)), 1) for g in G]
    if max(five) < HELP:
        return None
    one = np.arange(1, 35)
    v = np.interp(one, np.arange(19) * 2, VERTICAL[band])
    each = {}
    for t in targets:
        wet = _fom(v + np.interp(one, ELEV, G[round(t["deg"] / 10) % 36]), t["pct"])
        each[t["id"]] = [round(wet - _fom(v, t["pct"]), 1), round(wet - _fom(dipole, t["pct"]), 1)]
    return {"ft": int(round(d * engine.FT_PER_M, -1)), "gain": five, "each": each}
