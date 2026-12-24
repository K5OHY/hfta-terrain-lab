"""Free-space antenna designs for the built-in antenna list, modeled with nec2c.

Every design is horizontal, elements along y, beam toward +x, in free space.
Dimensions are in wavelengths and scaled at the design frequency (nec.F_MHZ);
a free-space pattern scales with wavelength, so one design serves every band.
Parasitic dimensions are optimized here (scipy Nelder-Mead) for forward gain
with a front-to-back floor, then the driven element is trimmed to resonance.

Run: python tools/antennas/designs.py terrain_lab/data/antennas.json
"""
import json
import math
import sys

import numpy as np
from scipy.optimize import minimize, brentq

import nec

WL = nec.WL
R_TUBE = 0.0095 / WL      # 19 mm average tubing diameter at 20 m, in wavelengths
DELTA_EFFECTIVE = 0.30    # share of the delta loop's height, from the bottom wire up
R_WIRE = 0.001 / WL       # about #12 wire


def seg(length_wl, per_wl=41):
    n = max(9, int(round(length_wl * per_wl)))
    return n + (1 - n % 2)    # odd, so the feed sits on the center segment


def line(x, half, z=0.0, r=R_TUBE):
    """An element along y centered at (x, 0, z), in wavelengths -> meters."""
    return (x * WL, -half * WL, z * WL, x * WL, half * WL, z * WL, r * WL, seg(2 * half))


def evaluate(wires, feed, tls=()):
    return nec.summary(nec.run(nec.deck(wires, feed, tls)))


def resonate(build, lo, hi):
    """Trim the driven parameter to X = 0 (keeps the pattern; makes it a realistic design)."""
    f = lambda p: evaluate(*build(p))["z"].imag
    try:
        return brentq(f, lo, hi, xtol=1e-5)
    except ValueError:
        return (lo + hi) / 2


# ------------------------------------------------------------------ designs

def _optimize(build, start, fb_floor, r_min, iters, restarts=int(__import__("os").environ.get("RESTARTS", "3"))):
    """Maximize forward gain, keeping F/B above fb_floor and the feed resistance above r_min.

    Without the resistance floor the optimizer finds superdirective designs (2 ohm
    feeds, narrow bandwidth) that no one builds.
    """
    def cost(p):
        try:
            s = evaluate(*build(p))
        except Exception:
            return 1e3
        r = s["z"].real if s["z"] is not None else 0.0
        x = abs(s["z"].imag) if s["z"] is not None else 1e3
        return (-s["gain_dbi"] + 1.0 * max(0.0, fb_floor - s["fb_db"])
                + 0.5 * max(0.0, r_min - r) + 0.02 * max(0.0, x - 10.0))
    p = np.asarray(start, float)
    best = None
    for _ in range(restarts):
        res = minimize(cost, p, method="Nelder-Mead",
                       options={"maxiter": iters, "xatol": 1e-5, "fatol": 1e-5, "adaptive": True})
        if best is None or res.fun < best.fun:
            best = res
        p = res.x
    return best.x

def dipole():
    def build(h):
        return [line(0, h, r=R_WIRE)], (1, seg(2 * h) // 2 + 1)
    h = resonate(build, 0.22, 0.26)
    return build(h), {"half_length_wl": round(h, 4)}


def inverted_v(apex_deg=120):
    droop = math.radians((180 - apex_deg) / 2)
    def build(h):
        n = seg(h)
        y, z = h * math.cos(droop) * WL, -h * math.sin(droop) * WL
        return [(0, -y, z, 0, 0, 0, R_WIRE * WL, n), (0, 0, 0, 0, y, z, R_WIRE * WL, n)], None
    # feed: a short horizontal center wire carries the source
    def build_fed(h):
        n = seg(h)
        y, z = h * math.cos(droop) * WL, -h * math.sin(droop) * WL
        g = 0.004 * WL
        wires = [(0, -y, z, 0, -g, 0, R_WIRE * WL, n), (0, -g, 0, 0, g, 0, R_WIRE * WL, 1),
                 (0, g, 0, 0, y, z, R_WIRE * WL, n)]
        return wires, (2, 1)
    h = resonate(build_fed, 0.22, 0.27)
    return build_fed(h), {"leg_wl": round(h, 4), "apex_deg": apex_deg}


def yagi(n, boom_wl, fb_floor):
    """n elements on a boom of boom_wl; optimizes half-lengths of the parasitics and the spacings."""
    def unpack(p):
        halves = list(p[:n])
        gaps = np.abs(p[n:])
        x = np.concatenate([[0], np.cumsum(gaps)])
        x = x * boom_wl / x[-1]
        return halves, x

    def build(p, drive=None):
        halves, x = unpack(p)
        if drive is not None:
            halves[1] = drive
        return [line(xi, hi) for xi, hi in zip(x, halves)], (2, seg(2 * halves[1]) // 2 + 1)

    start = [0.252, 0.236] + [0.226 - 0.003 * i for i in range(n - 2)] + \
            [0.18] + [1.0] * (n - 2)
    p = _optimize(build, start, fb_floor, r_min=20.0, iters=400 * n)
    d = resonate(lambda v: build(p, v), 0.20, 0.27)
    p = p.copy(); p[1] = d
    halves, x = unpack(p)
    return build(p), {"boom_wl": boom_wl, "positions_wl": [round(float(v), 4) for v in x],
                      "half_lengths_wl": [round(float(v), 4) for v in halves]}


def moxon():
    """Moxon rectangle: width A, driver tails B, gap C, reflector tails D (wavelengths)."""
    def build(p, a_override=None):
        a, b, c, d = p
        a = a_override if a_override is not None else a
        r = R_WIRE * WL
        hw = a / 2 * WL
        xd, xr = (d + c + b) * WL / 2, -(d + c + b) * WL / 2   # driver in front, reflector behind
        nA, nB, nD = seg(a), max(3, seg(b)), max(3, seg(d))
        wires = [
            (xd, -hw, 0, xd, hw, 0, r, nA),                       # 1 driver
            (xd, -hw, 0, xd - b * WL, -hw, 0, r, nB),             # 2 driver tail
            (xd, hw, 0, xd - b * WL, hw, 0, r, nB),               # 3
            (xr, -hw, 0, xr, hw, 0, r, nA),                       # 4 reflector
            (xr, -hw, 0, xr + d * WL, -hw, 0, r, nD),             # 5 reflector tail
            (xr, hw, 0, xr + d * WL, hw, 0, r, nD),               # 6
        ]
        return wires, (1, nA // 2 + 1)
    def cost(p):
        if min(p) <= 0.005:
            return 1e3
        try:
            s = evaluate(*build(p))
        except Exception:
            return 1e3
        return -s["gain_dbi"] - 0.15 * min(s["fb_db"], 35) + 0.5 * abs(s["z"].imag) / 50
    best = minimize(cost, [0.364, 0.052, 0.012, 0.068], method="Nelder-Mead",
                    options={"maxiter": 800, "xatol": 1e-5, "fatol": 1e-4})
    a, b, c, d = best.x
    return build(best.x), {"A_wl": round(a, 4), "B_wl": round(b, 4), "C_wl": round(c, 4), "D_wl": round(d, 4)}


def quad(n, spacing_wl):
    """Square loops in the y-z plane, fed at the bottom center (horizontal polarization)."""
    def loop(x, perim, tag0, r=R_WIRE):
        s = perim / 4 * WL
        h = s / 2
        xm = x * WL
        k = seg(perim / 4)
        rr = r * WL
        return [(xm, -h, -h, xm, h, -h, rr, k), (xm, h, -h, xm, h, h, rr, k),
                (xm, h, h, xm, -h, h, rr, k), (xm, -h, h, xm, -h, -h, rr, k)]

    def build(p, drive=None):
        perims = list(p[:n])
        if drive is not None:
            perims[1] = drive
        xs = [0.0] + [spacing_wl * (i + 1) for i in range(n - 1)]
        wires = []
        for i, (x, pr) in enumerate(zip(xs, perims)):
            wires += loop(x, pr, 4 * i)
        k = seg(perims[1] / 4)
        return wires, (5, k // 2 + 1)        # driven loop's bottom wire (tag 5)
    start = [1.05, 1.01] + [0.97] * (n - 2)
    p = _optimize(build, start, 18.0, r_min=40.0, iters=400 * n)
    d = resonate(lambda v: build(p, v), 0.95, 1.10)
    p = p.copy(); p[1] = d
    return build(p), {"spacing_wl": spacing_wl, "perimeters_wl": [round(float(v), 4) for v in p]}


def delta():
    """Full-wave equilateral triangle in the y-z plane, point up, fed at the center of the bottom wire.

    That feed point makes it horizontally polarized broadside. z = 0 is DELTA_EFFECTIVE of the
    way up: treated as a point there, as the engine does, it matches the whole loop in NEC
    over average ground within 0.3 dB rms at 2-34 deg (bottom wire 0.45 to 1.2 wavelengths up).
    So the app's height is measured to that point.
    """
    def build(perim):
        s = perim / 3 * WL
        h = s * math.sqrt(3) / 2
        lo, hi, r, k = -DELTA_EFFECTIVE * h, (1 - DELTA_EFFECTIVE) * h, R_WIRE * WL, seg(perim / 3)
        return [(0, -s / 2, lo, 0, s / 2, lo, r, k), (0, s / 2, lo, 0, 0, hi, r, k),
                (0, 0, hi, 0, -s / 2, lo, r, k)], (1, k // 2 + 1)
    p = resonate(build, 0.98, 1.12)
    h = p / 3 * math.sqrt(3) / 2
    return build(p), {"perimeter_wl": round(p, 4), "above_wl": round((1 - DELTA_EFFECTIVE) * h, 4), "below_wl": round(DELTA_EFFECTIVE * h, 4)}


def lpda(f_lo=13.5, f_hi=30.0, tau=0.90, sigma=0.06, z0=200.0):
    """Carrel log-periodic dipole array for 13.5-30 MHz, fed at the short end with a crossed line.

    Dimensions here are absolute (meters at the design frequency); the pattern is evaluated at nec.F_MHZ.
    """
    c = 299.792458
    l = c / f_lo * 0.5 * 1.05           # longest element a little below the low edge
    halves, xs, x = [], [], 0.0
    while l >= c / f_hi * 0.5 * 0.85:   # longest at the back (x = 0), shorter ones forward (+x)
        halves.append(l / 2)
        xs.append(x)
        x += 2 * sigma * l
        l *= tau
    r = 0.0125
    wires, tls = [], []
    for i, (xi, h) in enumerate(zip(xs, halves)):
        n = max(9, int(round(2 * h / (c / nec.F_MHZ) * 41)))
        n += 1 - n % 2
        wires.append((xi, -h, 0, xi, h, 0, r, n))
    for i in range(len(wires) - 1):
        n1, n2 = wires[i][7], wires[i + 1][7]
        tls.append((i + 1, n1 // 2 + 1, i + 2, n2 // 2 + 1, -z0))   # negative Z0: crossed (transposed) line
    k = len(wires)
    return (wires, (k, wires[-1][7] // 2 + 1), tls), {
        "range_mhz": [f_lo, f_hi], "tau": tau, "sigma": sigma, "elements": k,
        "boom_m_at_20m_design": round(xs[-1] - xs[0], 2)}


# ------------------------------------------------------------------ build the library

LIBRARY = [
    # id, label, builder, note
    ("ref_dipole", "Dipole (NEC reference)", lambda: dipole(), "check only"),
    ("inv_v", "Inverted V (120° apex)", lambda: inverted_v(120), "Common wire antenna; legs droop 30°."),
    ("delta", "Delta loop (bottom-fed)", lambda: delta(), "Full-wave triangle, point up, fed at the bottom center."),
    ("moxon", "Moxon rectangle", lambda: moxon(), "Compact 2-element wire beam."),
    ("quad2", "2-element quad", lambda: quad(2, 0.14), "Cubical quad, 0.14 λ spacing."),
    ("quad3", "3-element quad", lambda: quad(3, 0.17), "Cubical quad, 0.34 λ boom."),
    ("lpda", "Log-periodic (13.5–30 MHz)", lambda: lpda(), "Carrel design, τ 0.90, σ 0.06."),
    ("yagi7", "7-element Yagi (0.9 λ boom)", lambda: yagi(7, 0.90, 20), "Long-boom monoband Yagi."),
    ("yagi10", "10-element Yagi (1.6 λ boom)", lambda: yagi(10, 1.60, 20), "Very long boom, contest/big-gun class."),
    # NEC versions of HFTA's built-in sizes, for the comparison table only
    ("ref_yagi2", "2-el Yagi (NEC check)", lambda: yagi(2, 0.12, 8), "check only"),
    ("ref_yagi3", "3-el Yagi (NEC check)", lambda: yagi(3, 0.30, 15), "check only"),
    ("ref_yagi4", "4-el Yagi (NEC check)", lambda: yagi(4, 0.45, 18), "check only"),
    ("ref_yagi5", "5-el Yagi (NEC check)", lambda: yagi(5, 0.60, 20), "check only"),
    ("ref_yagi6", "6-el Yagi (NEC check)", lambda: yagi(6, 0.75, 20), "check only"),
    ("ref_yagi8", "8-el Yagi (NEC check)", lambda: yagi(8, 1.10, 20), "check only"),
]


def main(dest, only=None):
    out = {}
    try:
        out = json.load(open(dest))
    except Exception:
        pass
    for key, label, fn, note in LIBRARY:
        if only and key not in only:
            continue
        model, design = fn()
        s = evaluate(*model)
        e = np.arange(0, 91, 1.0)
        g = np.interp(e, s["elev"], s["gain"])
        out[key] = {"label": label, "note": note, "free_space_gain_dbi": round(s["gain_dbi"], 2),
                    "front_to_back_db": round(s["fb_db"], 1),
                    "feed_ohms": [round(s["z"].real, 1), round(s["z"].imag, 1)] if s["z"] else None,
                    "design_mhz": nec.F_MHZ, "design": design, "check_only": note == "check only",
                    "elev_deg": e.tolist(), "gain_dbi": [round(float(v), 3) for v in g]}
        print(f"{key:11s} {s['gain_dbi']:6.2f} dBi  F/B {s['fb_db']:5.1f} dB  Z {s['z']}")
        json.dump(out, open(dest, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], set(sys.argv[2:]) or None)
