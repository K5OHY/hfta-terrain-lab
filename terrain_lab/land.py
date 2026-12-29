"""Whether a SOTA summit in the US is on public land, from the USGS map of it (PAD-US 4.1).

It is a hint and no permission: the map has gaps, and a public summit can have private land all around it.
"""
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from . import area, ground
from .places import HEADERS

PAD = "https://edits.nationalmap.gov/arcgis/rest/services/PAD-US/PAD_US_4_1/MapServer/0/query"
CREDIT = "USGS PAD-US 4.1"
KEEP_S = 180 * 86400
US = re.compile(r"(W\d|K[HLP]\d)[A-Z]?/")
OPEN, LIMITED, PRIVATE = "public", "limited", "private"
_file, _lock, _have = ground.CACHE.parent / "land.json", threading.Lock(), None


def _all():
    global _have
    if _have is None:
        try:
            _have = json.loads(_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _have = {}
    return _have


def _query(geometry, kind):
    """The pieces of public land at a point or in an outline: [name, OA open / RA limited / XA closed / UK unknown] each."""
    def read():
        r = requests.post(PAD, headers=HEADERS, timeout=20, data={
            "geometry": json.dumps(geometry), "geometryType": kind, "inSR": 4326, "spatialRel": "esriSpatialRelIntersects",
            "where": "Category='Fee'", "outFields": "Unit_Nm,Loc_Nm,Mang_Name,Pub_Access", "returnGeometry": "false", "f": "json"})
        r.raise_for_status()
        j = r.json()
        if "features" not in j:
            raise RuntimeError(str(j)[:200])
        return j["features"]
    out = {}
    for f in ground._ask("land", read):
        a = {k.lower(): v for k, v in f["attributes"].items()}
        out[a["unit_nm"] or a["loc_nm"] or "Public land"] = a["pub_access"]
    return sorted(out.items())


def _say(found):
    """{"access", "name"} of a place, from what _query says about it."""
    if not found:
        return {"access": PRIVATE, "name": ""}
    closed = [n for n, a in found if a != "OA"]
    return {"access": LIMITED if closed else OPEN, "name": (closed or [n for n, _ in found])[0]}


def known(key):
    """What is known about a summit without asking anyone: a dict, or None. Outside the US it stays None."""
    q = _all().get(key)
    return q["land"] if q and time.time() - q["at"] < KEEP_S else None


def look(summits):
    """{number: {"access", "name"}} of summits given as {number: (latitude, longitude)}. Those that can't be found out now are left out."""
    out = {k: known(k) for k in summits if US.match(k)}
    todo = [k for k, v in out.items() if v is None]

    def one(k):
        try:
            return k, _say(_query({"x": summits[k][1], "y": summits[k][0]}, "esriGeometryPoint"))
        except Exception:
            return k, None
    if todo:
        with ThreadPoolExecutor(6) as pool:
            new = {k: v for k, v in pool.map(one, todo) if v}
        out.update(new)
        with _lock:
            _all().update({k: {"land": v, "at": int(time.time())} for k, v in new.items()})
            try:
                area._write(_file, json.dumps(_have))
            except OSError:
                pass                                        # it's looked up again next time
    return {k: v for k, v in out.items() if v}


def within(rings):
    """The names of the open public land that reaches into an activation zone."""
    ring = rings[0][::max(1, len(rings[0]) // 300)]
    return [n for n, a in _query({"rings": [[[x, y] for y, x in [*ring, ring[0]]]], "spatialReference": {"wkid": 4326}}, "esriGeometryPolygon") if a == "OA"]
