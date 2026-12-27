"""The US population as a target: 54 metro areas, weighed by their people and by how often 20 m is open that far.

The same list, statistics and rules as POTA Terrain's US score (https://github.com/K5OHY/pota-terrain, scoring/score.py).
us20.json has, for each distance in km, how often 20 m is open and at which arrival angles, from VOACAP. Other bands aren't worked out.
"""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import aoa

KEY, NAME, BANDS = "POP", "US population", ("20m",)
# name, latitude, longitude, millions of people (2020 census metro areas, rounded)
METROS = [
    ("New York", 40.71, -74.01, 20.1), ("Chicago", 41.88, -87.63, 9.6), ("Washington", 38.90, -77.04, 6.4), ("Philadelphia", 39.95, -75.17, 6.2),
    ("Miami", 25.76, -80.19, 6.1), ("Atlanta", 33.75, -84.39, 6.1), ("Boston", 42.36, -71.06, 4.9), ("Detroit", 42.33, -83.05, 4.4),
    ("Tampa", 27.95, -82.46, 3.2), ("Baltimore", 39.29, -76.61, 2.8), ("Orlando", 28.54, -81.38, 2.7), ("Charlotte", 35.23, -80.84, 2.7),
    ("Pittsburgh", 40.44, -80.00, 2.4), ("Cincinnati", 39.10, -84.51, 2.3), ("Columbus", 39.96, -83.00, 2.1), ("Indianapolis", 39.77, -86.16, 2.1),
    ("Cleveland", 41.50, -81.69, 2.1), ("Nashville", 36.16, -86.78, 2.0), ("Virginia Beach", 36.85, -75.98, 1.8), ("Providence", 41.82, -71.41, 1.7),
    ("Jacksonville", 30.33, -81.66, 1.6), ("Raleigh", 35.78, -78.64, 1.4), ("Richmond", 37.54, -77.44, 1.3), ("Louisville", 38.25, -85.76, 1.3),
    ("Hartford", 41.77, -72.67, 1.2), ("Buffalo", 42.89, -78.88, 1.2), ("Birmingham", 33.52, -86.80, 1.1), ("Rochester", 43.16, -77.61, 1.1),
    ("Los Angeles", 34.05, -118.24, 13.2), ("Dallas", 32.78, -96.80, 7.6), ("Houston", 29.76, -95.37, 7.1), ("Phoenix", 33.45, -112.07, 4.8),
    ("San Francisco", 37.77, -122.42, 4.7), ("Riverside", 33.95, -117.40, 4.6), ("Seattle", 47.61, -122.33, 4.0), ("Minneapolis", 44.98, -93.27, 3.7),
    ("San Diego", 32.72, -117.16, 3.3), ("Denver", 39.74, -104.99, 3.0), ("St. Louis", 38.63, -90.20, 2.8), ("San Antonio", 29.42, -98.49, 2.6),
    ("Portland", 45.52, -122.68, 2.5), ("Sacramento", 38.58, -121.49, 2.4), ("Austin", 30.27, -97.74, 2.3), ("Las Vegas", 36.17, -115.14, 2.3),
    ("Kansas City", 39.10, -94.58, 2.2), ("San Jose", 37.34, -121.89, 2.0), ("Milwaukee", 43.04, -87.91, 1.6), ("Oklahoma City", 35.47, -97.52, 1.4),
    ("Memphis", 35.15, -90.05, 1.3), ("New Orleans", 29.95, -90.07, 1.3), ("Salt Lake City", 40.76, -111.89, 1.3), ("Tucson", 32.22, -110.97, 1.0),
    ("Tulsa", 36.15, -95.99, 1.0), ("Fresno", 36.74, -119.79, 1.0)]


@lru_cache(maxsize=1)
def _data():
    d = json.loads((Path(__file__).parent / "data" / "us20.json").read_text())
    km = sorted(int(k) for k in d)
    return km, [d[str(k)]["open"] for k in km], np.array([d[str(k)]["pct"] for k in km])


def here(lat, lon):
    """Whether the statistics fit this place: in or near North America, 13° north or higher."""
    return lat > 13 and -180 <= lon <= -50


def target(lat, lon, band):
    """The target as area.targets has them, or None. ways: one entry a metro area, on headings 10° apart, with its share of the score."""
    if band not in BANDS or not here(lat, lon):
        return None
    KM, OPEN, PCT = _data()
    all_ = []
    for _, la, lo, people in METROS:
        km = aoa._km(lat, lon, la, lo)
        if km < KM[0]:                                      # in the skip zone
            continue
        pct = np.array([np.interp(km, KM, PCT[:, i]) for i in range(PCT.shape[1])])
        low = pct[:aoa.FOM_MAX_DEG].sum() / 100              # closer cities arrive steeper than the engine works out
        if low >= .5:
            all_.append((round(aoa._bearing(lat, lon, la, lo) / 10) * 10 % 360, pct, people * float(np.interp(km, KM, OPEN)) * low))
    total, by = sum(w for *_, w in all_), {}
    for deg, _, w in all_:
        by[deg] = by.get(deg, 0) + w
    all_ = [m for m in all_ if m[2] > 0 and by[m[0]] >= .02 * total]      # headings with under 2% of the people are dropped
    if not all_:
        return None
    total = sum(w for *_, w in all_)
    return {"id": KEY, "name": NAME, "deg": max(by, key=by.get),
            "ways": [{"deg": deg, "pct": [float(v) for v in pct], "share": w / total} for deg, pct, w in all_]}
