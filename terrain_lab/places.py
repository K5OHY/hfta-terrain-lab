"""Turning what a ham types (grid square, address, ZIP) into coordinates,
and great-circle headings to common DX areas."""

import math
import re
import time

import requests

from .version import MODEL_VERSION

# Identify the app to the free geocoders, as their usage policies ask.
HEADERS = {"User-Agent": f"HF-Terrain-Lab/{MODEL_VERSION} (+https://hfta-lab.web.app)"}

GRID_RE = re.compile(r"^[A-R]{2}[0-9]{2}([A-X]{2}([0-9]{2})?)?$", re.I)

# Representative points for each DX area; headings are computed from the station.
DX_AREAS = {  # label: (lat, lon), using the usual continent abbreviations
    "EU": (50.1, 8.7),        # Europe (Frankfurt)
    "JA": (35.7, 139.7),      # Japan (Tokyo)
    "AS": (39.9, 116.4),      # Asia (Beijing)
    "OC": (-33.9, 151.2),     # Oceania (Sydney)
    "SA": (-23.5, -46.6),     # South America (Sao Paulo)
    "AF": (-27.0, 25.0),      # Southern Africa, the same point as its arrival-angle statistics (aoa.REGION_CENTERS)
    "NA": (39.0, -98.0),      # North America (Kansas)
    "Carib": (18.5, -69.9),   # Caribbean (Santo Domingo)
}


def grid_to_latlon(grid):
    """Center of a 4, 6 or 8 character Maidenhead locator."""
    g = grid.strip().upper()
    lon = (ord(g[0]) - 65) * 20 - 180
    lat = (ord(g[1]) - 65) * 10 - 90
    lon += int(g[2]) * 2
    lat += int(g[3])
    w, h = 2.0, 1.0
    if len(g) >= 6:
        w, h = w / 24, h / 24
        lon += (ord(g[4]) - 65) * w
        lat += (ord(g[5]) - 65) * h
    if len(g) == 8:
        w, h = w / 10, h / 10
        lon += int(g[6]) * w
        lat += int(g[7]) * h
    return lat + h / 2, lon + w / 2


_NUM = r"[+-]?\d{1,3}(?:\.\d+)?"
_DEG = rf"({_NUM})(?:[\s°:d]+(\d{{1,2}}(?:\.\d+)?)(?:[\s':m]+(\d{{1,2}}(?:\.\d+)?))?)?[\s°'\"dms]*?"
_ANGLE = rf"([NSEW]?)\s*{_DEG}\s*([NSEW]?)"
_WAYS = [re.compile(p, re.I) for p in (
    rf"({_NUM})()()[\s°]+({_NUM})()()[\s°]*",                          # two plain numbers
    rf"{_ANGLE}\s*[,;]\s*{_ANGLE}",                                    # a comma between them
    rf"([NS])\s*{_DEG}\s*([EW])\s*{_DEG}\s*", rf"{_DEG}\s*([NS])\s*{_DEG}\s*([EW])")]       # letters, all before or all after


def coordinates(text):
    """(lat, lon) from coordinates as other programs copy them, or None: decimal degrees, degrees with minutes and seconds,
    N/S/E/W before or after, brackets, labels, or a map link with @lat,lon."""
    q = text.strip().translate(str.maketrans({"−": "-", "–": "-", "º": "°", "˚": "°", "′": "'", "’": "'", "‘": "'", "″": '"', "”": '"', "“": '"'})).replace("''", '"')
    link = re.search(r"(?:@|[?&=/](?:q|ll|query)=|geo:)(-?\d{1,3}\.\d+)(?:,|%2C)\s*(-?\d{1,3}\.\d+)", q, re.I)
    if link:
        q = f"{link[1]}, {link[2]}"
    q = re.sub(r"\b(?:latitude|longitude|lat|lon|long|lng|gps)\b\.?\s*[:=]?", " ", q, flags=re.I).strip(" ()[]{},;\t\n")
    for n, way in enumerate(_WAYS):
        m = way.fullmatch(q)
        if m:
            break
    else:
        return None
    g = m.groups()
    if n == 0:
        g = "", *g[:3], "", "", *g[3:], ""
    elif n == 2:
        g = *g[:4], "", *g[4:], ""
    elif n == 3:
        g = "", *g[:4], "", *g[4:]

    def angle(before, deg, mins, sec, after):
        v = abs(float(deg)) + float(mins or 0) / 60 + float(sec or 0) / 3600
        letter = (before or after).upper()
        return (-v if deg.startswith("-") or letter in ("S", "W") else v), letter
    (a, x), (b, y) = angle(*g[:5]), angle(*g[5:])
    if bool(x) != bool(y) or x and (x in "NS") == (y in "NS"):
        return None
    if x in ("E", "W") or not x and abs(a) > 90 >= abs(b):      # longitude first
        a, b = b, a
    return (a, b) if abs(a) <= 90 and abs(b) <= 180 else None


def find(query):
    """Grid square, 'lat, lon', or an address/ZIP (OpenStreetMap Nominatim, then Esri, Photon and the US Census geocoder).

    Returns (lat, lon, label) or raises ValueError.
    """
    q = query.strip()
    if GRID_RE.match(q):
        lat, lon = grid_to_latlon(q)
        return lat, lon, f"grid {q.upper()}"
    at = coordinates(q)
    if at:
        return *at, f"{at[0]:.5f}, {at[1]:.5f}"
    errors = []
    for name, lookup in (("OpenStreetMap", _nominatim), ("Esri", _esri), ("Photon", _photon), ("US Census", _census)):
        try:
            hit = lookup(q)
        except Exception as e:   # blocked, busy or down: try the next geocoder
            errors.append(f"{name}: {e}")
            continue
        if hit:
            return hit
        errors.append(f"{name}: no match")
    if all(e.endswith("no match") for e in errors):
        raise ValueError("No match. Try a grid square (e.g. FN31pk) or lat, lon.")
    raise ValueError(f"Address lookup failed ({'; '.join(errors)}). Try a grid square or lat, lon.")


def _json(url, params):
    """GET and parse JSON; a non-JSON answer (e.g. a block page) becomes a readable error."""
    r = requests.get(url, params=params, headers=HEADERS, timeout=10)
    try:
        r.raise_for_status()
        return r.json()
    except ValueError:
        raise RuntimeError(f"HTTP {r.status_code}, not JSON: {r.text[:80].strip()!r}")
    except requests.HTTPError:
        raise RuntimeError(f"HTTP {r.status_code}")


def _nominatim(q):
    hits = _json("https://nominatim.openstreetmap.org/search", {"q": q, "format": "json", "limit": 1})
    if hits:
        return float(hits[0]["lat"]), float(hits[0]["lon"]), hits[0].get("display_name", q)


def near(box):
    """What to call the land inside [west, south, east, north]: "Near" the town in its middle, else its best-known peak, else its county.

    "" where the map has no name for it.
    """
    w, s, e, n = box
    lat, lon = (s + n) / 2, (w + e) / 2
    a = _json("https://nominatim.openstreetmap.org/reverse",
              {"lat": f"{lat:.4f}", "lon": f"{lon:.4f}", "zoom": 13, "format": "jsonv2", "accept-language": "en"}).get("address") or {}
    town = next((a[k] for k in ("village", "hamlet", "town", "city", "municipality") if a.get(k)), None)
    if a and not town:
        time.sleep(1.1)                                    # one question a second, as the service asks
        peaks = _json("https://nominatim.openstreetmap.org/search",
                      {"q": "[natural=peak]", "viewbox": f"{w},{s},{e},{n}", "bounded": 1, "limit": 40, "format": "jsonv2", "accept-language": "en"})
        off = lambda p: math.hypot(float(p["lat"]) - lat, (float(p["lon"]) - lon) * math.cos(math.radians(lat)))
        best = min((p for p in peaks if p.get("name")), key=lambda p: (-round(p.get("importance") or 0, 2), off(p)), default=None)
        town = best and best["name"]
    wide = a.get("state") if a.get("country_code") in ("us", "ca") else a.get("country")
    first = f"Near {town}" if town else a.get("county") or (a.get("state") if a.get("state") != wide else None)
    return ", ".join(t for t in (first, wide or a.get("country")) if t)


def _esri(q):
    """Esri World Geocoder, single searches without storing results (no key needed)."""
    c = _json("https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates",
              {"SingleLine": q, "maxLocations": 1, "outFields": "", "f": "json"}).get("candidates") or []
    if c and c[0].get("score", 0) >= 80:
        return float(c[0]["location"]["y"]), float(c[0]["location"]["x"]), c[0].get("address", q)


def _photon(q):
    feats = _json("https://photon.komoot.io/api/", {"q": q, "limit": 1}).get("features") or []
    if feats:
        lon, lat = feats[0]["geometry"]["coordinates"][:2]
        p = feats[0].get("properties", {})
        label = ", ".join(str(p[k]) for k in ("name", "city", "state", "country") if p.get(k)) or q
        return float(lat), float(lon), label


def _census(q):
    """US street addresses only."""
    j = _json("https://geocoding.geo.census.gov/geocoder/locations/onelineaddress",
              {"address": q, "benchmark": "Public_AR_Current", "format": "json"})
    m = (j.get("result") or {}).get("addressMatches") or []
    if m:
        c = m[0]["coordinates"]
        return float(c["y"]), float(c["x"]), m[0].get("matchedAddress", q)


def bearing_to(lat1, lon1, lat2, lon2):
    """Initial great-circle heading, degrees true."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def compass_name(deg):
    names = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
             "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return names[int((deg % 360) / 22.5 + 0.5) % 16]
