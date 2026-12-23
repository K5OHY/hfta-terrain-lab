"""Extends horizontal-antenna patterns above 35°, where the OpenHFTA engine stops.

Above 35° the ground reflection lands close to the tower, so a simpler
two-ray model does well: the direct ray plus one reflection off the local
ground plane, with the horizontal-polarization Fresnel coefficient. For each
angle the plane is a smooth weighted fit to the terrain around the spot where
that reflection lands (it also extends behind the tower, where the reflection
lands at steep angles over sloping ground), so the curve has no jumps; over
flat ground it is exactly the flat-ground two-ray result. The element factor
in the vertical plane is none for a dipole (broadside) and a beamwidth-based
roll-off for Yagis; a stack is a set of point sources. The model is offset to
meet the engine at 34.5° with no step.
"""

from functools import lru_cache

import numpy as np

from . import rays

FULL = np.arange(0.25, 90.0 + 0.125, 0.25)
METHOD = ("two-ray (direct + one Fresnel reflection, full |Γh|) over a ground plane fitted around each "
          "angle's reflection point, offset to join the core at 34.5°")
# typical half-power beamwidth in the vertical (H) plane, degrees. The engine
# has no such roll-off up to 35° (it matches a plain two-ray model there), so
# the roll-off only shapes the curve above 35°.
YAGI_BW = {"2-el Yagi": 120, "3-el Yagi": 105, "4-el Yagi": 95, "5-el Yagi": 85,
           "6-el Yagi": 78, "8-el Yagi": 68}


def _elem(bw):
    if callable(bw):          # an imported pattern: amplitude vs elevation (radians)
        return bw
    if bw is None:
        return lambda e: np.ones_like(np.asarray(e, dtype=float))
    def f(e):
        db = np.maximum(-3.0 * (2 * np.degrees(np.abs(e)) / bw) ** 2, -25.0)
        return 10 ** (db / 20)
    return f


def _model_db(dist_m, ground_m, heights_ft, phases, freq, bw, epsr, sigma):
    """Two-ray field (dB, arbitrary scale) at FULL over a per-angle local ground plane."""
    d = np.asarray(dist_m, dtype=float)
    g = np.asarray(ground_m, dtype=float) - float(ground_m[0])
    th = np.radians(FULL)[:, None]                                    # (A, 1)
    k = 2 * np.pi * freq / rays.C
    eps_c = rays.eps_complex(freq, epsr, sigma)
    elem = _elem(bw)
    total = np.zeros(len(FULL), dtype=complex)
    for h_ft, ph in zip(heights_ft, phases):
        z = h_ft / 3.28084
        # where a flat-ground reflection would land, and a smooth window around it
        xc = z / np.tan(th)
        width = np.maximum(45.0, xc)
        w = np.exp(-(((d[None, :] - xc) / width) ** 2))               # (A, P)
        sw, sx, sy = w.sum(1), (w * d).sum(1), (w * g).sum(1)
        sxx, sxy = (w * d * d).sum(1), (w * d * g).sum(1)
        den = sw * sxx - sx ** 2
        slope = np.where(den > 1e-9, (sw * sxy - sx * sy) / np.where(den > 1e-9, den, 1), 0.0)
        icpt = (sy - slope * sx) / sw
        alpha = np.arctan(slope)
        t = th[:, 0]
        # image of the source (0, z) in the plane y = icpt + slope * x
        nrm = np.sqrt(1 + slope ** 2)
        dist = (z - icpt) / nrm
        ax, ay = 2 * dist * slope / nrm, z - 2 * dist / nrm
        psi = t - alpha
        ok = (dist > 0) & (np.sin(psi) > 1e-6)
        gam = rays.fresnel(np.where(ok, psi, 0.1), eps_c, "h")
        beta = 2 * alpha - t                                          # incident ray elevation
        refl = np.where(ok, gam * elem(beta) * np.exp(1j * k * (ax * np.cos(t) + ay * np.sin(t))), 0)
        total += ph * (elem(t) * np.exp(1j * k * z * np.sin(t)) + refl)
    return 20 * np.log10(np.maximum(np.abs(total), 1e-6))


@lru_cache(maxsize=128)
def _flat_model_db(dist_m, heights_ft, phases, freq, bw, epsr, sigma):
    """_model_db over flat ground: the same at every heading of a sweep, so worked out once."""
    out = _model_db(dist_m, np.zeros(len(dist_m)), heights_ft, phases, freq, bw, epsr, sigma)
    out.flags.writeable = False
    return out


def join(engine_angles, engine_db, model_db):
    """Engine values up to 35°, the model (shifted to match) above."""
    # The engine's last two bins (34.75° and 35°) are edge artifacts (they step
    # by up to 2.5 dB), so the engine supplies 0.25-34.5° and the model the rest.
    a = np.asarray(engine_angles)[:-2]
    e = np.asarray(engine_db, dtype=float)[:-2]
    n = len(a)
    m = a >= 30
    # skip null regions, where small shifts in the null angle swamp the offset
    good = m & (e > e.max() - 12) & (model_db[:n] > model_db[:n].max() - 12)
    off = float(np.median((e - model_db[:n])[good if good.sum() >= 4 else m]))
    hi = model_db[n:] + off
    step = e[-1] - (model_db[n - 1] + off)               # make the join exact at 35°
    hi = hi + step * np.exp(-(FULL[n:] - a[-1]) / 2.5)
    return np.concatenate([e, hi])


def extend(dist_m, ground_m, engine_angles, gain, flat,
           heights_ft, phases, freq, ant, epsr, sigma, elem=None):
    """Full 0.25-90° terrain and flat-ground curves for a horizontal antenna.

    elem: optional amplitude-vs-elevation function (radians) of an imported pattern.
    """
    bw = elem if elem is not None else YAGI_BW.get(ant)
    mg = _model_db(dist_m, ground_m, heights_ft, phases, freq, bw, epsr, sigma)
    mf = _flat_model_db(tuple(dist_m), tuple(heights_ft), tuple(phases), freq, bw, epsr, sigma)
    return join(engine_angles, gain, mg), join(engine_angles, flat, mf)
