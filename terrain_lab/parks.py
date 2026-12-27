"""Outlines, roads and trails of POTA parks, from the files POTA Terrain (https://k5ohy.github.io/pota-terrain) draws its pictures from.

There are files for parks in the US and Canada. They come from the web once and are then kept on this computer.
"""

import gzip
import json
import re
import time
from functools import lru_cache

import requests

from . import ground
from .places import HEADERS

SITE = "https://k5ohy.github.io/pota-terrain/"
POTA = "https://api.pota.app/park/"
KEEP_S = 30 * 86400                     # look for new parks after a month
GX, GY = 2880, 1840                     # the grid the lines are drawn on (pota-terrain, scoring/lines.py)
NUMBER = re.compile(r"([A-Z0-9]{1,2})-?(\d{4,5})")
OLD = {"K": "US", "VE": "CA"}           # how the numbers used to begin
# parks in several states whose file isn't under the state their entry in the list has
ELSEWHERE = {"US-0367": "mn", "US-0376": "mo", "US-0680": "ny", "US-0703": "tn", "US-0722": "tn", "US-0723": "ms", "US-0824": "wa", "US-4236": "wi"}


class NoPark(ValueError):
    """A park that can't be used, with a message for the person."""


def _fetch(path, keep=None):
    """A file of the site, from this computer if it's there and not older than keep seconds."""
    f = ground.CACHE.parent / "parks" / path.replace("/", "-")
    fresh = f.exists() and (keep is None or time.time() - f.stat().st_mtime < keep)
    if not fresh:
        try:
            r = requests.get(SITE + path, headers=HEADERS, timeout=30)
            if r.status_code == 404:
                return None
            r.raise_for_status()
        except requests.RequestException:
            if not f.exists():
                raise NoPark("The park list couldn't be reached. Check the internet connection, or draw the area yourself.")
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


def _all():
    return _list(int(time.time() // 86400))


def number(q):
    """'us 0035', 'K-0035' or 'US-0035' as US-0035, or None."""
    m = NUMBER.fullmatch(re.sub(r"\s+", "-", q.strip().upper()))
    return f"{OLD.get(m[1], m[1])}-{m[2]}" if m else None


def _entry(p):
    return {"id": p[0], "name": p[1], "where": p[2].split("-")[-1], "outline": p[0].startswith(("US-", "CA-"))}


def find(q, most=8):
    """Parks by number or by words of their name, those with an outline first."""
    n = number(q)
    if n:
        return [_entry(p) for p in _all() if p[0] == n]
    words = q.lower().split()
    if not words or len(q.strip()) < 3:
        return []
    hits = [_entry(p) for p in _all() if all(w in p[1].lower() for w in words)]
    return sorted(hits, key=lambda p: (not p["outline"], not p["name"].lower().startswith(words[0]), len(p["name"])))[:most]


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


@lru_cache(maxsize=4)
def park(key):
    """A park with its outline, roads and trails. Without an outline: only where it is, as far as POTA knows."""
    key = number(key) or key
    p = next((_entry(p) for p in _all() if p[0] == key), None)
    if p is None:
        raise NoPark(f"There's no park {key} in the POTA list.")
    if p["outline"]:
        raw = _fetch(f"l/{ELSEWHERE.get(key, p['where'].lower())}-{key}.gz")
        rings, lines = read(raw) if raw else ([], [])
        if rings:
            return {**p, "rings": rings, "lines": lines}
    out = {**p, "outline": False, "rings": [], "lines": []}
    try:
        j = requests.get(POTA + key, headers=HEADERS, timeout=10).json()
        if j and j.get("latitude"):
            out.update(lat=float(j["latitude"]), lon=float(j["longitude"]))
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        pass
    return out
