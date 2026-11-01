"""Turning what a ham types (grid square, address, ZIP) into coordinates,
and great-circle headings to common DX areas."""

import math
import re

import requests

GRID_RE = re.compile(r"^[A-R]{2}[0-9]{2}([A-X]{2}([0-9]{2})?)?$", re.I)

# Representative points for each DX area; headings are computed from the station.
DX_AREAS = {  # label: (lat, lon), using the usual continent abbreviations
    "EU": (50.1, 8.7),        # Europe (Frankfurt)
    "JA": (35.7, 139.7),      # Japan (Tokyo)
    "AS": (39.9, 116.4),      # Asia (Beijing)
    "OC": (-33.9, 151.2),     # Oceania (Sydney)
    "SA": (-23.5, -46.6),     # South America (Sao Paulo)
    "AF": (-1.3, 36.8),       # Africa (Nairobi)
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


def find(query):
    """Grid square, 'lat, lon', or an address/ZIP (via OpenStreetMap Nominatim).

    Returns (lat, lon, label) or raises ValueError.
    """
    q = query.strip()
    if GRID_RE.match(q):
        lat, lon = grid_to_latlon(q)
        return lat, lon, f"grid {q.upper()}"
    m = re.match(r"^\s*(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)\s*$", q)
    if m:
        return float(m.group(1)), float(m.group(2)), q
    try:
        r = requests.get("https://nominatim.openstreetmap.org/search",
                         params={"q": q, "format": "json", "limit": 1},
                         headers={"User-Agent": "HFTA-Web/0.2 (ham radio terrain tool)"},
                         timeout=15)
        r.raise_for_status()
        hits = r.json()
    except Exception as e:
        raise ValueError(f"Address lookup failed ({e}). Try a grid square or lat, lon.")
    if not hits:
        raise ValueError("No match. Try a grid square (e.g. FN31pk) or lat, lon.")
    return float(hits[0]["lat"]), float(hits[0]["lon"]), hits[0].get("display_name", q)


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
