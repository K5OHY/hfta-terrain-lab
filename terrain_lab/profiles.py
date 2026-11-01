"""Turning a dense terrain profile into the OpenHFTA core's point budget.

The core takes at most 148 profile points (engine.MAX_POINTS). A uniform
resample can silently drop a narrow ridge or move the horizon, so instead:

1. Always keep both endpoints and, for each antenna height, the point that sets
   the horizon seen from that antenna.
2. Then repeatedly add the point where the reduced profile (straight lines
   between kept points) is furthest from the dense one, until the budget is
   used or the worst error is below `tol_m`. This is the Douglas-Peucker /
   max-error-insertion idea, measured vertically, so ridges, peaks and slope
   breaks go in first.

The result reports how many points were kept and the worst and RMS vertical
error, so a profile 148 points can't represent closely is visible, not hidden.
"""

import math

import numpy as np

METHOD = "max-error insertion (Douglas-Peucker style), endpoints and antenna horizon points forced"


def horizon_index(d, h, antenna_m):
    """Index of the profile point that sets the horizon seen from an antenna antenna_m above the tower base."""
    if len(d) < 2:
        return 0
    ang = np.arctan2(h[1:] - (h[0] + antenna_m), d[1:])
    return 1 + int(np.argmax(ang))


def horizon_deg(d, h, antenna_m):
    if len(d) < 2:
        return 0.0
    return float(np.degrees(np.arctan2(h[1:] - (h[0] + antenna_m), d[1:]).max()))


def reduce_profile(d, h, max_points=148, antenna_m=(), tol_m=0.02):
    """(reduced d, reduced h, stats) with at most max_points points.

    d, h: dense profile in meters starting at the tower (d[0] = 0), increasing d.
    antenna_m: antenna heights above the tower base, whose horizon points are kept.
    """
    d = np.asarray(d, dtype=float)
    h = np.asarray(h, dtype=float)
    n = len(d)
    stats = {"method": METHOD, "points_in": n, "points_out": n, "max_points": int(max_points),
             "max_error_m": 0.0, "rms_error_m": 0.0, "reduced": False}
    if n <= max_points:
        return d, h, stats
    if max_points < 2:
        raise ValueError("The point budget must allow at least the two endpoints.")

    keep = np.zeros(n, dtype=bool)
    keep[[0, n - 1]] = True
    for z in antenna_m:
        keep[horizon_index(d, h, float(z))] = True
    while keep.sum() > max_points:          # more antennas than budget: keep the top antenna's point
        extra = np.flatnonzero(keep)[1:-1]
        keep[extra[0]] = False

    err = np.zeros(n)
    while keep.sum() < max_points:
        sel = np.flatnonzero(keep)
        err = np.abs(h - np.interp(d, d[sel], h[sel]))
        j = int(np.argmax(err))
        if err[j] <= tol_m:
            break
        keep[j] = True
    sel = np.flatnonzero(keep)
    err = np.abs(h - np.interp(d, d[sel], h[sel]))
    stats.update(points_out=int(len(sel)), max_error_m=round(float(err.max()), 3),
                 rms_error_m=round(float(math.sqrt(np.mean(err ** 2))), 3), reduced=True)
    return d[sel], h[sel], stats
