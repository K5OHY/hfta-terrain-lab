"""Vertical antennas over terrain (our own model; OpenHFTA is horizontal only).

The radiator is split into short vertical current elements with the usual
sinusoidal current; each element radiates cos(elevation) and is traced over
the terrain with rays.field() using vertical-polarization reflection.

Gain is referenced to the power the antenna would radiate over perfect
ground, so near-field ground loss (radials, ground under the antenna) is not
included: real verticals over real ground are lower, typically by 1-3 dB or
more with few radials.
"""

import numpy as np

from . import rays

FT_PER_M = 3.28084
ANGLES = np.arange(0.25, 90.0 + 0.125, 0.25)
N_SEG = 24

VERTICALS = {  # id: (label, length in wavelengths, how height is used)
    "v_qw": ("1/4-wave vertical (ground-mounted, radials)", 0.25, "ground"),
    "v_gp": ("1/4-wave ground plane (elevated)", 0.25, "base"),
    "v_hw": ("1/2-wave vertical dipole", 0.5, "center"),
    "v_58": ("5/8-wave vertical", 0.625, "base"),
}
HEIGHT_LABEL = {"ground": None, "base": "Base height", "center": "Feedpoint (center) height"}


def elem(elev):
    return np.abs(np.cos(elev))  # rays from behind the tower arrive with |elevation| > 90°


def sources(ant, height_m, freq_mhz):
    """(z list, weights, height actually used in m, note)."""
    _, length, mode = VERTICALS[ant]
    lam = rays.C / freq_mhz
    L = length * lam
    note = ""
    if mode == "ground":
        base = 0.0
    elif mode == "base":
        base = max(0.0, height_m)
    else:  # center-fed half-wave: the bottom must clear the ground
        need = L / 2 + 0.3
        if height_m < need:
            note = f"Raised to {need * FT_PER_M:.0f} ft so the bottom clears the ground."
        base = max(height_m, need) - L / 2
    u = (np.arange(N_SEG) + 0.5) / N_SEG * L          # along the radiator from its bottom
    k = 2 * np.pi / lam
    if mode == "center":
        cur = np.cos(k * (u - L / 2))
    else:
        cur = np.sin(k * (L - u))
    z = base + u
    used = base + (L / 2 if mode == "center" else 0.0)
    return z, cur * (L / N_SEG), used, note


def pattern_db(dist_m, ground_m, ant, height_m, freq_mhz, epsr, sigma, diffraction=True):
    """Gain (dBi) at ANGLES for a vertical over the profile, plus its flat-ground reference."""
    z, w, used, note = sources(ant, height_m, freq_mhz)
    f_terr = rays.field(dist_m, ground_m, z, w, freq_mhz, epsr, sigma, "v", elem, ANGLES, diffraction)
    f_flat = rays.flat_field(z, w, freq_mhz, epsr, sigma, "v", elem, ANGLES)
    fine = np.linspace(0, 90, 1441)
    f_pec = rays.flat_field(z, w, freq_mhz, epsr, sigma, "v", elem, fine, perfect=True)
    power = np.trapezoid(np.abs(f_pec) ** 2 * np.cos(np.radians(fine)), np.radians(fine))
    to_db = lambda f: 10 * np.log10(np.maximum(2 * np.abs(f) ** 2 / power, 1e-4))
    return to_db(f_terr), to_db(f_flat), used, note
