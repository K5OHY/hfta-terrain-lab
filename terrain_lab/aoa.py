"""Arrival-angle statistics and HFTA's Figure of Merit.

HFTA weights an elevation pattern by how often each elevation angle is the one
signals actually use on a path (its .PRN "elevation statistics" files), and
reports the result as a single Figure of Merit in dBi. HFTA only ships those
statistics for a fixed list of transmitter sites.

This module uses our own statistics, generated with VOACAP for a worldwide grid
of transmitter locations to seven target regions (tools/build_aoa_grid.py), so a
Figure of Merit can be given for any station. The method follows N6BV's
description of how the HFTA files were made; see AOA_STATS.md for how the two
compare.
"""

from __future__ import annotations

import json
import math
import os
from functools import lru_cache

import numpy as np

GRID_PATH = os.path.join(os.path.dirname(__file__), "data", "aoa_grid.npz")

REGION_NAMES = {"EU": "Europe", "JA": "Japan / Far East", "SA": "South America", "AS": "South Asia",
                "AF": "Southern Africa", "OC": "Australia / Pacific", "US": "USA"}
# Region centers, used to pick the region the beam points at.
REGION_CENTERS = {"EU": (50.0, 12.0), "JA": (36.0, 138.0), "SA": (-18.0, -58.0), "AS": (20.0, 80.0),
                  "AF": (-27.0, 25.0), "OC": (-33.0, 150.0), "US": (39.0, -96.0)}
AUTO_MAX_OFF_DEG = 35.0   # auto-pick a region only if the beam points within this of it
FOM_MAX_DEG = 34          # HFTA's Figure of Merit uses 1-34° (its pattern ends at 35°)
NEAREST_MAX_KM = 1500.0   # islands: fall back to the nearest computed cell within this


@lru_cache(maxsize=1)
def _grid():
    if not os.path.exists(GRID_PATH):
        return None
    z = np.load(GRID_PATH, allow_pickle=False)
    return {"lats": z["lats"].astype(float), "lons": z["lons"].astype(float),
            "regions": [str(r) for r in z["regions"]], "bands": [str(b) for b in z["bands"]],
            "pct": z["pct100"].astype(float) / 100.0, "have": z["have"],
            "criteria": json.loads(str(z["criteria"])), "months": z["months"].tolist(),
            "ssn": z["ssn"].tolist()}


def available():
    return _grid() is not None


def _bearing(lat1, lon1, lat2, lon2):
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return math.degrees(math.atan2(y, x)) % 360


def _km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def regions_from(lat, lon):
    """Every target region with its short-path bearing and distance from the station."""
    out = []
    for k, (la, lo) in REGION_CENTERS.items():
        out.append({"id": k, "name": REGION_NAMES[k], "deg": round(_bearing(lat, lon, la, lo)),
                    "km": round(_km(lat, lon, la, lo))})
    return out


def auto_region(lat, lon, brg):
    """The region the beam heading points at (within AUTO_MAX_OFF_DEG), or None."""
    best, off = None, 999.0
    for r in regions_from(lat, lon):
        if r["km"] < 1500:      # the station is in or next to this region
            continue
        d = abs((r["deg"] - brg + 180) % 360 - 180)
        if d < off:
            best, off = r["id"], d
    return best if off <= AUTO_MAX_OFF_DEG else None


NO_REGION = "none"       # asked for by areas without statistics: don't borrow another region's


def pick_region(lat, lon, brg, region=None):
    """The region asked for, none if the area has no statistics, else the one the beam points at."""
    if region == NO_REGION:
        return None
    return region if region in REGION_NAMES else auto_region(lat, lon, brg)


def distribution(lat, lon, region, band):
    """Percent of open time per 1° elevation bin (1..N°) for this station, region and band.

    Bilinear interpolation between the four surrounding grid cells (longitude wraps).
    Returns None when there is no grid or no statistics for this region here.
    """
    g = _grid()
    if g is None or region not in g["regions"] or band not in g["bands"]:
        return None
    lats, lons = g["lats"], g["lons"]
    k, m = g["regions"].index(region), g["bands"].index(band)
    la = min(max(lat, lats[0]), lats[-1])
    i = int(np.clip(np.searchsorted(lats, la) - 1, 0, len(lats) - 2))
    ty = (la - lats[i]) / (lats[i + 1] - lats[i])
    step = lons[1] - lons[0]
    x = ((lon - lons[0]) % 360) / step
    j0 = int(math.floor(x)) % len(lons)
    j1 = (j0 + 1) % len(lons)
    tx = x - math.floor(x)
    acc, wsum = np.zeros(g["pct"].shape[-1]), 0.0
    for ii, wy in ((i, 1 - ty), (i + 1, ty)):
        for jj, wx in ((j0, 1 - tx), (j1, tx)):
            w = wy * wx
            if w <= 0 or not g["have"][ii, jj, k]:
                continue
            acc += w * g["pct"][ii, jj, k, m]
            wsum += w
    if wsum <= 0 or acc.sum() <= 0:
        # Islands and coasts: the surrounding ocean cells were not computed.
        # Use the nearest cell that has statistics, if it is close enough.
        best, best_km = None, NEAREST_MAX_KM
        for ii in range(len(lats)):
            for jj in range(len(lons)):
                if not g["have"][ii, jj, k] or g["pct"][ii, jj, k, m].sum() <= 0:
                    continue
                d = _km(lat, lon, float(lats[ii]), float(lons[jj]))
                if d < best_km:
                    best, best_km = (ii, jj), d
        if best is None:
            return None
        acc = g["pct"][best[0], best[1], k, m].astype(float)
    return acc / acc.sum() * 100.0


def figure_of_merit(pattern_db, angles, pct):
    """HFTA's Figure of Merit: 10·log10(Σ linear gain(θ) × share(θ)) over 1..34°.

    `pct` is the percentage of open time per 1° bin starting at 1°. Matches
    OpenHFTA's compute_fom (reverse-engineered from HFTA); shares are fractions.
    Returns (fom_dbi, share_used_pct) where share_used_pct is the part of the
    statistics that falls within 1..34° (the rest is above the pattern range).
    """
    angles = np.asarray(angles, dtype=float)
    pattern_db = np.asarray(pattern_db, dtype=float)
    s, used = 0.0, 0.0
    for a in range(1, FOM_MAX_DEG + 1):
        if a - 1 >= len(pct):
            break
        i = int(np.argmin(abs(angles - a)))
        p = float(pct[a - 1]) / 100.0
        s += 10 ** (pattern_db[i] / 10.0) * p
        used += p
    if s <= 0:
        return None, round(used * 100, 1)
    return 10 * math.log10(s), round(used * 100, 1)


def report(lat, lon, brg, band, gain, flat, angles, region=None):
    """The Figure of Merit block for an analysis result, or None when unavailable."""
    if not available() or lat is None or lon is None:
        return None
    choices = regions_from(lat, lon)
    auto = auto_region(lat, lon, brg)
    reg = pick_region(lat, lon, brg, region)
    base = {"regions": choices, "auto_region": auto, "region": reg}
    if region == NO_REGION:
        return {**base, "note": "There's no signal data for this area from here, so there's no score. Pick a region from the list to score this heading."}
    if reg is None:
        return {**base, "note": "The beam doesn't point at one of the target regions. Pick one to score this heading."}
    pct = distribution(lat, lon, reg, band)
    if pct is None:
        return {**base, "note": f"No arrival-angle statistics for {REGION_NAMES[reg]} from here on {band}."}
    fom_t, used = figure_of_merit(gain, angles, pct)
    fom_f, _ = figure_of_merit(flat, angles, pct)
    off = None
    for c in choices:
        if c["id"] == reg:
            off = round(abs((c["deg"] - brg + 180) % 360 - 180))
    peak_angle = int(np.argmax(pct)) + 1
    g = _grid()
    return {
        **base,
        "region_name": REGION_NAMES[reg],
        "off_beam_deg": off,
        "pct": [round(float(v), 2) for v in pct],
        "angles": list(range(1, len(pct) + 1)),
        "fom_terrain_dbi": None if fom_t is None else round(fom_t, 2),
        "fom_flat_dbi": None if fom_f is None else round(fom_f, 2),
        "fom_delta_db": None if fom_t is None or fom_f is None else round(fom_t - fom_f, 2),
        "share_in_range_pct": used,
        "most_common_deg": peak_angle,
        "source": {"method": "VOACAP (voacapl), isotropic antennas, most reliable mode's takeoff angle",
                   "months": g["months"], "ssn_levels": g["ssn"], "criteria": g["criteria"],
                   "grid_deg": float(g["lats"][1] - g["lats"][0])},
    }
