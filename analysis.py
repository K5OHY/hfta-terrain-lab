"""Plain-language readouts from an elevation pattern and a terrain profile."""

import math

import numpy as np


def lobes(gain, angles, within_db=10.0, min_prominence_db=3.0):
    """Peaks within `within_db` of the strongest, low angle to high.

    Ripples smaller than `min_prominence_db` are ignored.
    Returns a list of (gain_dbi, angle_deg).
    """
    g = np.asarray(gain, dtype=float)
    n = len(g)
    peaks = [i for i in range(n)
             if (i == 0 or g[i] > g[i - 1]) and (i == n - 1 or g[i] >= g[i + 1])]
    out = []
    for i in peaks:
        # prominence: drop to the lowest point before reaching higher ground
        left = i
        while left > 0 and g[left - 1] <= g[i]:
            left -= 1
        right = i
        while right < n - 1 and g[right + 1] <= g[i]:
            right += 1
        base = max(g[left:i + 1].min(), g[i:right + 1].min())
        if g[i] >= g.max() - within_db and (g[i] - base >= min_prominence_db or g[i] == g.max()):
            out.append((float(g[i]), float(angles[i])))
    return out


def deep_nulls(gain, angles, depth_db=10.0):
    """Minima more than `depth_db` below the lobes on both sides."""
    g = np.asarray(gain, dtype=float)
    out = []
    for i in range(1, len(g) - 1):
        if g[i] < g[i - 1] and g[i] <= g[i + 1]:
            if min(g[:i].max(), g[i + 1:].max()) - g[i] > depth_db:
                out.append((float(g[i]), float(angles[i])))
    return out


def ground_slope(dist_m, height_m, over_m=1200.0):
    """Average slope (degrees, + rises) of the ground in front of the tower."""
    d = np.asarray(dist_m, dtype=float)
    h = np.asarray(height_m, dtype=float)
    m = d <= over_m
    if m.sum() < 3:
        return 0.0
    slope = np.polyfit(d[m], h[m], 1)[0]
    return math.degrees(math.atan(slope))


def horizon_angle(dist_m, height_m, antenna_m):
    """Highest angle (degrees) at which terrain blocks the view from the antenna."""
    d = np.asarray(dist_m, dtype=float)[1:]
    h = np.asarray(height_m, dtype=float)[1:] - (height_m[0] + antenna_m)
    if not len(d):
        return 0.0
    return float(np.degrees(np.arctan2(h, d)).max())


def mean_delta(gain, flat, angles, lo, hi):
    m = (angles >= lo) & (angles <= hi)
    if not m.any():
        return None
    return float(np.mean(np.asarray(gain)[m] - np.asarray(flat)[m]))


def verdict(delta_low, lo, hi, heading_name):
    if delta_low is None:
        return "neutral", ""
    if delta_low >= 1.0:
        return "good", (f"Your terrain toward {heading_name} helps: about "
                        f"{delta_low:+.1f} dB at low angles ({lo:g}–{hi:g}°) compared "
                        f"with the same antenna over flat ground.")
    if delta_low <= -1.0:
        return "bad", (f"Your terrain toward {heading_name} hurts: about "
                       f"{delta_low:+.1f} dB at low angles ({lo:g}–{hi:g}°) compared "
                       f"with the same antenna over flat ground.")
    return "neutral", (f"Toward {heading_name} your terrain makes little difference at "
                       f"low angles ({delta_low:+.1f} dB over {lo:g}–{hi:g}°) compared "
                       f"with flat ground.")
