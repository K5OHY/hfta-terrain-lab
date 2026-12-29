"""Places to analyze by their number or name: POTA parks, WWFF areas and SOTA summits.

Parks in the US and Canada come with their outline, roads and trails, from the files POTA Terrain (https://k5ohy.github.io/pota-terrain)
draws its pictures from. Any other park gets a rough circle around its listed place, and a summit its activation zone, worked out from the
elevation. The lists come from their own programs' sites once a month and are kept on this computer: SOTA asks that its data isn't copied
to other websites, so nothing of it is in this repository, and the hosted site doesn't offer this.
"""

import csv
import gzip
import io
import json
import math
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from functools import lru_cache

import numpy as np
import requests

from . import ground
from .places import HEADERS

SITE = "https://k5ohy.github.io/pota-terrain/"
POTA = "https://api.pota.app/park/"
KEEP_S = 30 * 86400                     # look for new parks after a month
KEEP_SOTA_S = 7 * 86400                 # SOTA's list comes with who was on a summit last
GX, GY = 2880, 1840                     # the grid the lines are drawn on (pota-terrain, scoring/lines.py)
SOTA = "https://storage.sota.org.uk/summitslist.csv"
WWFF = "https://wwff.co/wwff-data/wwff_directory.csv"
SUMMIT, AREA = re.compile(r"[A-Z0-9]{1,4}/[A-Z]{2}-\d{3}"), re.compile(r"[A-Z0-9]{1,4}FF-\d{4}")
ZONE_M = 25                             # SOTA general rules 3.5: the activation zone normally reaches this far down from the top
FAR_M = 160_000                         # the widest activation zone it follows
ROUGH_KM = 1.6                          # radius of the circle around a park without an outline
NUMBER = re.compile(r"([A-Z0-9]{1,2})-?(\d{4,5})")
OLD = {"K": "US", "VE": "CA"}           # how the numbers used to begin
# parks in several states whose file isn't under the state their entry in the list has
ELSEWHERE = {"US-0367": "mn", "US-0376": "mo", "US-0680": "ny", "US-0703": "tn", "US-0722": "tn", "US-0723": "ms", "US-0824": "wa", "US-4236": "wi"}


class NoPark(ValueError):
    """A park that can't be used, with a message for the person."""


def _fetch(path, keep=None):
    """A file of the site, or of another one by its whole address, from this computer if it's there and not older than keep seconds."""
    f = ground.CACHE.parent / "parks" / (path.rsplit("/", 1)[-1] if path.startswith("http") else path.replace("/", "-"))
    fresh = f.exists() and (keep is None or time.time() - f.stat().st_mtime < keep)
    if not fresh:
        try:
            r = requests.get(path if path.startswith("http") else SITE + path, headers=HEADERS, timeout=60)
            if r.status_code == 404:
                return None
            r.raise_for_status()
        except requests.RequestException:
            if not f.exists():
                raise NoPark("The list of places couldn't be reached. Check the internet connection, or draw the area yourself.")
        else:
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f.name + ".tmp")
            tmp.write_bytes(r.content)
            tmp.replace(f)
    return f.read_bytes()


@lru_cache(maxsize=1)
def _list(day):
    raw = _fetch("all-parks.json", KEEP_S)
    if raw is None:
        raise NoPark("The park list couldn't be reached. Draw the area yourself.")
    return json.loads(raw)


def today():
    return int(time.time() // 86400)


def _all():
    return _list(today())


def names():
    """{number: name} of the POTA parks, empty while the list can't be reached."""
    try:
        return {p[0]: p[1] for p in _all()}
    except (NoPark, ValueError):
        return {}


def _rows(raw, first):
    """The rows of a list, whose heading is the line that starts with `first`."""
    text = raw.decode("utf-8-sig", "replace")
    return csv.DictReader(io.StringIO(text[max(0, text.find(first)):]))


def _place(row, lat, lon):
    try:
        at = float(row[lat]), float(row[lon])
    except (TypeError, ValueError, KeyError):
        return None
    return at if any(at) and abs(at[0]) <= 90 and abs(at[1]) <= 180 else None


def read_sota(raw, today=None):
    """{number: (name, region, lat, lon, height in m, stats)} of the summits that count today."""
    def whole(v):
        return int(v) if (v or "").strip().isdigit() else 0

    def stats(r):
        """What it's worth and how often it was activated. The last time as 2026-12-14, None if never."""
        last = re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", (r.get("ActivationDate") or "").strip())
        return {"points": whole(r.get("Points")), "bonus": whole(r.get("BonusPoints")), "count": whole(r.get("ActivationCount")),
                "last": f"{last[3]}-{last[2]}-{last[1]}" if last else None, "by": (r.get("ActivationCall") or "").strip()}
    out, today = {}, today or date.today()
    for r in _rows(raw, "SummitCode"):
        at = _place(r, "Latitude", "Longitude")
        try:
            d, m, y = (r.get("ValidTo") or "").split("/")
            if at and date(int(y), int(m), int(d)) >= today:
                out[r["SummitCode"].upper()] = (r["SummitName"], r["AssociationName"], *at, float(r["AltM"]), stats(r))
        except (ValueError, KeyError):
            continue
    return out


def read_wwff(raw):
    """{number: (name, program, lat, lon, None)} of the areas in use."""
    out = {}
    for r in _rows(raw, "reference"):
        at = _place(r, "latitude", "longitude")
        if at and r.get("status") == "active":
            out[r["reference"].upper()] = (r["name"], r.get("program") or "", *at, None)
    return out


_other, _other_lock = {}, {"SOTA": threading.Lock(), "WWFF": threading.Lock()}


def _others(kind):
    """The list of SOTA summits or WWFF areas. A list that couldn't be reached isn't asked for again for five minutes."""
    with _other_lock[kind]:
        old = _other.get(kind)
        if old and time.time() < old[0]:
            if isinstance(old[1], NoPark):
                raise old[1]
            return old[1]
        try:
            raw = _fetch(SOTA, KEEP_SOTA_S) if kind == "SOTA" else _fetch(WWFF, KEEP_S)
            got = (read_sota if kind == "SOTA" else read_wwff)(raw or b"")
            if not got:
                raise NoPark(f"The {kind} list couldn't be read. Draw the area yourself.")
        except NoPark as e:
            _other[kind] = time.time() + 300, e
            raise
        _other[kind] = time.time() + 86400, got
        return got


def _kind(key):
    return "SOTA" if SUMMIT.fullmatch(key) else "WWFF" if AREA.fullmatch(key) else "POTA"


def number(q):
    """'us 0035', 'K-0035' or 'US-0035' as US-0035, a WWFF or SOTA number in capitals, or None."""
    plain = q.strip().upper()
    if _kind(plain) != "POTA":
        return plain
    m = NUMBER.fullmatch(re.sub(r"\s+", "-", q.strip().upper()))
    return f"{OLD.get(m[1], m[1])}-{m[2]}" if m else None


def _entry(p):
    return {"kind": "POTA", "id": p[0], "name": p[1], "where": p[2].split("-")[-1], "outline": p[0].startswith(("US-", "CA-"))}


def _listed(kind, key, r):
    return {"kind": kind, "id": key, "name": r[0], "where": r[1], "outline": False, "lat": r[2], "lon": r[3], "high_m": r[4], **({"stats": r[5]} if len(r) > 5 else {})}


def find(q, most=6):
    """Places by number or by words of their name: parks first, then summits and WWFF areas."""
    n = number(q)
    if n and _kind(n) != "POTA":
        r = _others(_kind(n)).get(n)
        return [_listed(_kind(n), n, r)] if r else []
    if n:
        return [_entry(p) for p in _all() if p[0] == n]
    words = q.lower().split()
    if not words or len(q.strip()) < 3:
        return []
    hits = [_entry(p) for p in _all() if all(w in p[1].lower() for w in words)]
    out = sorted(hits, key=lambda p: (not p["outline"], not p["name"].lower().startswith(words[0]), len(p["name"])))[:most]

    def more(kind):
        try:
            hits = [(k, r) for k, r in _others(kind).items() if all(w in r[0].lower() for w in words)]
        except NoPark:                                      # the parks are still worth showing
            return []
        hits.sort(key=lambda h: (not h[1][0].lower().startswith(words[0]), len(h[1][0])))
        return [_listed(kind, *h) for h in hits[:most]]
    with ThreadPoolExecutor(2) as pool:
        return out + [p for hits in pool.map(more, ("SOTA", "WWFF")) for p in hits]


def circle(lat, lon, km=ROUGH_KM):
    k = math.cos(math.radians(lat))
    return [[round(lat + km / 111.32 * math.cos(a), 5), round(lon + km / 111.32 / k * math.sin(a), 5)] for a in np.linspace(0, 2 * math.pi, 48, endpoint=False)]


def zone(lat, lon, high_m, stop=None):
    """The activation zone of a summit: (its rings, the top's latitude and longitude, whether the elevation is measured bare ground).

    That is the ground around the top that is at most ZONE_M lower, without a break. Maps cut off sharp tops, so up to 15 m of what the
    listed height has more than the map is added to the map's top: the zone then errs on the small side.
    """
    from rasterio.features import shapes
    from rasterio.transform import from_origin
    ky, kx = 111320, 111320 * math.cos(math.radians(lat))
    out = [700.0] * 4                                       # how far it looks to the west, south, east and north, in meters
    top = None
    while True:
        w, s, e, n = lon - out[0] / kx, lat - out[1] / ky, lon + out[2] / kx, lat + out[3] / ky
        wide, high = out[0] + out[2], out[1] + out[3]
        sharp = max(wide, high) <= 4300                     # past that it is a mesa miles across, and the usual map is as good
        step = 5 if max(wide, high) < 3000 else 10 if sharp else max(30, max(wide, high) / 3000)
        G = ground.Ground(w, s, e, n, pad=200, sharp=sharp, stop=stop)
        ny, nx = round(high / step), round(wide / step)
        dy, dx = (n - s) / ny, (e - w) / nx
        la, lo = n - (np.arange(ny) + .5) * dy, w + (np.arange(nx) + .5) * dx
        z = G.at(*np.meshgrid(la, lo, indexing="ij"))
        if top is None:
            off = np.hypot(*np.meshgrid((la - lat) * ky, (lo - lon) * kx, indexing="ij"))
            r, c = np.unravel_index(np.argmax(np.where(off <= 120, z, -np.inf)), z.shape)       # listed places are up to 100 m off
            top, place = float(z[r, c]) + min(15.0, max(0.0, high_m - float(z[r, c]))), (float(la[r]), float(lo[c]))
        near = (z >= top - ZONE_M).astype(np.uint8)
        r, c = min(ny - 1, int((n - place[0]) / dy)), min(nx - 1, int((place[1] - w) / dx))
        near[r, c] = 1                                      # also where a coarser map cuts the top off
        for shape, _ in shapes(near, mask=near == 1, transform=from_origin(w, n, dx, dy)):
            rings = [[[round(y, 6), round(x, 6)] for x, y in q[:-1]] for q in shape["coordinates"]]
            if _holds(rings, la[r], lo[c]):
                break
        y, x = np.array(rings[0]).T
        edge = [x.min() < w + dx, y.min() < s + dy, x.max() > e - dx, y.max() > n - dy]
        more = [v * 2.5 if go else v for v, go in zip(out, edge)]
        if any(edge) and max(more[0] + more[2], more[1] + more[3]) < FAR_M:      # it goes on: look farther out on those sides
            out = more
            continue
        i, j = G.index(np.array([lat]), np.array([lon]))
        src = G.src[i, j][0]
        if not sharp:                                       # leave out dips of a few acres, which would make it slow to draw
            rings = [q for k, q in enumerate(rings) if not k or len(q) > 24]
        return ([_smooth(q, dy) for q in rings], (round(place[0], 6), round(place[1], 6)),
                bool(src < len(ground.ORDER) and ground.SOURCES[ground.ORDER[src]]["kind"] == "bare"))


_zones, _zone_locks = {}, {}


def _zone(key, stop=None):
    with _zone_locks.setdefault(key, threading.Lock()):     # the page asks for the outline and for the time at once
        if key not in _zones:
            r = _others("SOTA")[key]
            rings, top, bare = zone(r[2], r[3], r[4], stop)
            _zones[key] = {"rings": rings, "top": top, "bare": bare}
        return _zones[key]


def summits(rings, most=60):
    """(the SOTA summits listed inside an area, the highest first, and how many there are)."""
    from .area import bounds, inside
    w, s, e, n = bounds(rings)
    near = [(k, r) for k, r in _others("SOTA").items() if s <= r[2] <= n and w <= r[3] <= e]
    if near:
        ok = inside(rings, np.array([r[2] for _, r in near]), np.array([r[3] for _, r in near]))
        near = sorted((h for h, yes in zip(near, ok) if yes), key=lambda h: (-h[1][4], h[0]))
    return [_listed("SOTA", *h) for h in near[:most]], len(near)


def _smooth(ring, step):
    """An outline that runs along square cells, without its stairs."""
    pts = np.array(ring)
    parts = [a + (b - a) * np.arange(k)[:, None] / k for a, b in zip(pts, np.roll(pts, -1, 0)) for k in [max(1, round(abs(b - a)[0] / step), round(abs(b - a)[1] / step))]]
    pts = np.concatenate(parts)
    if len(pts) > 11:
        pts = sum(np.roll(pts, k, 0) for k in range(-2, 3)) / 5
    return [[round(y, 6), round(x, 6)] for y, x in pts.tolist()]


def _holds(rings, lat, lon):
    from .area import inside
    return bool(inside(rings, np.array([lat]), np.array([lon]))[0])


def read(raw):
    """(rings, lines) of the widest view in a file: rings [[lat, lon], ...], and lines {road: True or False (a trail), line: [[lat, lon], ...]}."""
    b, p, view = gzip.decompress(raw), 0, None

    def number():
        nonlocal p
        v = s = 0
        while True:
            c = b[p]
            p += 1
            v |= (c & 127) << s
            s += 7
            if c < 128:
                return v

    while p < len(b):                                       # the close-up, then the whole park where that is wider
        n = int.from_bytes(b[p:p + 2], "little")
        head = json.loads(b[p + 2:p + 2 + n])
        p += 2 + n
        w, s, e, north = head["bb"]
        rings, lines = [], []
        for _ in range(head["n"]):
            t, x, y, pts = number(), 0, 0, []
            for _ in range(t >> 2):
                v = number()
                x += -(v + 1) // 2 if v & 1 else v // 2
                v = number()
                y += -(v + 1) // 2 if v & 1 else v // 2
                pts.append([round(north - y / GY * (north - s), 5), round(w + x / GX * (e - w), 5)])
            if t & 3:
                lines.append({"road": t & 3 == 1, "line": pts})
            elif len(pts) > 3:
                rings.append(pts[:-1] if pts[0] == pts[-1] else pts)
        view = rings, lines
    return view


def _same(key, name):
    """The POTA park with an outline that a WWFF area in the US or Canada is, or None. Most have the same number in both programs."""
    twin = {"KFF": "US", "VEFF": "CA"}.get(key.split("-")[0])
    p = twin and next((p for p in _all() if p[0] == f"{twin}-{key[-4:]}"), None)
    if not p or not name or not p[1].lower().startswith(name.lower()[:8]):
        return None
    got = park(p[0])
    return got if got["shape"] == "outline" else None


@lru_cache(maxsize=1)
def _areas(day):
    return {r[0]: r[2].split() for r in json.loads(_fetch("parks.json", KEEP_S) or "[]") if " " in r[2]}


def areas(key, one):
    """The areas of POTA Terrain that a park is in. One across a state line has a part of its outline in each; `one` is the area of any other."""
    try:
        return _areas(today()).get(key) or [one]
    except (NoPark, ValueError):
        return [one]


@lru_cache(maxsize=8)
def park(key):
    """A place with what to analyze there: rings, and how they came about: shape "outline", "zone" or "rough".

    lines are its roads and trails, None where they have to come from somewhere else."""
    key = number(key) or key
    kind = _kind(key)
    if kind != "POTA":
        r = _others(kind).get(key)
        if r is None:
            raise NoPark(f"There's no {key} in the {kind} list.")
        p = {**_listed(kind, key, r), "lines": None}
        if kind == "SOTA":
            return {**p, **_zone(key), "shape": "zone"}
        same = _same(key, r[0])
        if same:
            return {**p, **{k: same[k] for k in ("rings", "lines", "shape")}}
        return {**p, "rings": [circle(r[2], r[3])], "shape": "rough"}
    p = next((_entry(p) for p in _all() if p[0] == key), None)
    if p is None:
        raise NoPark(f"There's no park {key} in the POTA list.")
    if p["outline"]:
        rings, lines = [], []
        for a in areas(key, ELSEWHERE.get(key, p["where"].lower())):
            raw = _fetch(f"l/{a}-{key}.gz")
            if raw:
                more = read(raw)
                rings, lines = rings + more[0], lines + more[1]
        if rings:
            return {**p, "rings": rings, "lines": lines, "shape": "outline"}
    try:
        j = requests.get(POTA + key, headers=HEADERS, timeout=15).json()
        lat, lon = float(j["latitude"]), float(j["longitude"])
    except (requests.RequestException, ValueError, TypeError, KeyError):
        raise NoPark(f"POTA's site didn't say where {key} is. Find it on the map and draw around it.")
    return {**p, "outline": False, "lat": lat, "lon": lon, "rings": [circle(lat, lon)], "lines": None, "shape": "rough"}
