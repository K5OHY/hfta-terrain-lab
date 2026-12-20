"""Plain-language readouts from an elevation pattern and a terrain profile."""

import math

import numpy as np


def lobes(gain, angles, within_db=10.0, min_prominence_db=3.0, ref_max=None):
    """Peaks within `within_db` of the strongest (or of `ref_max`), low angle to high.

    Ripples smaller than `min_prominence_db` are ignored. Pass ref_max (e.g. the
    OpenHFTA-range maximum) so an estimate elsewhere can't decide which lobes are kept.
    Returns a list of (gain_dbi, angle_deg).
    """
    g = np.asarray(gain, dtype=float)
    n = len(g)
    top = float(g.max()) if ref_max is None else float(ref_max)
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
        if g[i] >= top - within_db and (g[i] - base >= min_prominence_db or i == int(np.argmax(g)) or g[i] == top):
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


def power_ratio_db(gain, flat, angles, lo, hi):
    """Ratio of the average linear power gains over the window, in dB.

    Unlike mean_delta (each angle's dB difference counted equally), deep nulls
    count for little here, so the two can differ by several dB.
    """
    m = (angles >= lo) & (angles <= hi)
    if not m.any():
        return None
    g = 10 ** (np.asarray(gain, dtype=float)[m] / 10)
    f = 10 ** (np.asarray(flat, dtype=float)[m] / 10)
    return float(10 * np.log10(g.mean() / f.mean()))


def verdict(delta_low, lo, hi, heading_name):
    """Tone and a sentence that says exactly which statistic it reports."""
    if delta_low is None:
        return "neutral", ""
    stat = f"modeled mean dB difference over {lo:g}–{hi:g}° vs flat ground"
    if delta_low >= 1.0:
        return "good", f"Toward {heading_name} your terrain helps: {stat} {delta_low:+.1f} dB."
    if delta_low <= -1.0:
        return "bad", f"Toward {heading_name} your terrain hurts: {stat} {delta_low:+.1f} dB."
    return "neutral", f"Toward {heading_name} your terrain makes little difference: {stat} {delta_low:+.1f} dB."
