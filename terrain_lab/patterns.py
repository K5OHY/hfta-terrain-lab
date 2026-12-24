"""Read an antenna's free-space elevation pattern from antenna-modeling output.

HFTA's own antennas are a built-in element shape (cos(θ·60/BW)) times a gain
factor. To use a real antenna instead, the engine needs the antenna's
FREE-SPACE gain (dBi) versus elevation along the beam heading: the terrain
supplies the ground reflections, so a pattern modeled over ground would count
the ground twice.

Accepted input:
- NEC output (.out/.txt from 4nec2, nec2c, NEC-4, or an MMANA-GAL model run
  in 4nec2): the RADIATION PATTERNS table. The azimuth (phi) cut with the
  highest gain is used.
- A table of elevation and gain: EZNEC's far-field table ("Deg  V dB  H dB
  Tot dB"), a spreadsheet CSV, or two plain columns (elevation°, gain dBi).

Horizontal polarization is used where the file gives it, as the engine models
horizontal antennas. A mostly vertical antenna is refused, a partly vertical one
gets a warning, and so does a file that doesn't say (one unlabeled gain column).
"""

import re

import numpy as np

from . import maa

FLOOR_DB = -60.0           # NEC writes -999.99 for "no field"
MAX_STEP_DEG = 5.0
LEFT_OUT_DB = 0.5          # warn when dropping the vertical part weakens the signal by this much
MIN_TOP_DEG = 35.0         # the engine needs the pattern at least up to here

_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


class PatternError(ValueError):
    pass


VERTICAL = ("This pattern is mostly vertically polarized. The terrain engine models "
            "horizontal antennas, so use a horizontal antenna's pattern.")


def _floats(line):
    return [float(x) for x in re.findall(_NUM, line)]


def _freq(text):
    m = re.search(r"FREQUENCY\s*[=:]?\s*(" + _NUM + r")\s*MHZ", text, re.I)
    if m:
        return float(m.group(1))
    m = re.search(r"(" + _NUM + r")\s*MHz", text)
    return float(m.group(1)) if m else None


def _parse_nec(text):
    """(elev, gain_dbi, notes) from the RADIATION PATTERNS table of NEC output."""
    i = text.upper().rfind("RADIATION PATTERNS")
    if i < 0:
        return None
    rows = []
    started = False
    for line in text[i:].splitlines()[1:]:
        u = line.upper()
        if not started:
            if "THETA" in u or "DEGREES" in u or "DB" in u or not line.strip():
                continue
        nums = _floats(line.split("LINEAR")[0].split("RIGHT")[0].split("LEFT")[0])
        if len(nums) < 5:
            if started:
                break
            continue
        started = True
        rows.append(nums[:5])            # theta, phi, vert dB, hor dB, total dB
    if not rows:
        return None
    a = np.array(rows)
    best = None
    for phi in np.unique(a[:, 1]):
        cut = a[a[:, 1] == phi]
        top = cut[:, 4].max()
        if best is None or top > best[0]:
            best = (top, phi)
    phi0 = best[1]
    pts = {}
    # forward cut: phi0 with elevation 90 - theta; theta < 0 or the phi0+180 cut give the back side
    for theta, phi, v, h, tot in a:
        if abs(phi - phi0) > 1e-6:
            continue
        e = 90.0 - theta
        if -90.0 <= e <= 90.0:
            pts[round(e, 4)] = (v, h, tot)
    if not pts:
        return None
    e = np.array(sorted(pts))
    v = np.array([pts[x][0] for x in e]); h = np.array([pts[x][1] for x in e]); t = np.array([pts[x][2] for x in e])
    notes = [f"NEC output: radiation pattern cut at azimuth (phi) {phi0:g}°, the direction of strongest gain."]
    return e, v, h, t, notes


_ANGLE_WORDS = ("elev", "deg", "angle", "theta", "zenith")
_GAIN_PREF = (("h db", "hor", "horiz", "h-pol", "hpol"), ("tot", "total", "gain", "dbi", "db"))


def _parse_table(text):
    """(elev, v, h, tot, notes) from a header + numeric rows, or plain two-column rows."""
    lines = text.splitlines()
    header, rows = None, []
    for line in lines:
        nums = _floats(line)
        words = re.sub(_NUM, " ", line).strip()
        if len(nums) >= 2 and len(words.replace(",", "").replace(";", "").replace("\t", "").strip()) == 0:
            rows.append(nums)
        elif rows and len(nums) < 2:
            if len(rows) >= 5:
                break          # end of the first table
            rows = []
        elif not rows and any(w in line.lower() for w in _ANGLE_WORDS):
            header = line
    if len(rows) < 5:
        return None
    width = min(len(r) for r in rows)
    a = np.array([r[:width] for r in rows])
    ang_col, gain_col, kind = 0, width - 1, "last column"
    zenith = False
    if header:
        cols = [c.strip().lower() for c in re.split(r",|;|\t|\s{2,}", header.strip()) if c.strip()]
        if len(cols) == width:
            for j, c in enumerate(cols):
                if any(w in c for w in _ANGLE_WORDS):
                    ang_col = j
                    zenith = "theta" in c or "zenith" in c
                    break
            for pref in _GAIN_PREF:
                hit = [j for j, c in enumerate(cols) if j != ang_col and any(p in c for p in pref)]
                if hit:
                    gain_col = hit[-1] if pref is _GAIN_PREF[1] else hit[0]
                    kind = cols[gain_col]
                    break
    vcol = hcol = None
    if header:
        cols = [c.strip().lower() for c in re.split(r",|;|\t|\s{2,}", header.strip()) if c.strip()]
        if len(cols) == width:
            vcol = next((j for j, c in enumerate(cols) if c.startswith(("v db", "vert", "v-pol", "vpol"))), None)
            hcol = next((j for j, c in enumerate(cols) if c.startswith(("h db", "hor", "h-pol", "hpol"))), None)
    ang = a[:, ang_col]
    if zenith:
        ang = 90.0 - ang
    g = a[:, gain_col]
    keep = (ang >= -90) & (ang <= 90)
    if keep.sum() < 5:
        return None
    order = np.argsort(ang[keep])
    e, g = ang[keep][order], g[keep][order]
    e, idx = np.unique(e, return_index=True)
    g = g[idx]
    pick = lambda j: None if j is None else a[:, j][keep][order][idx]
    v, h = pick(vcol), pick(hcol)
    notes = [f"Table of {len(rows)} rows; elevation from column {ang_col + 1}, gain from "
             f"{'the ' + kind + ' column' if header else 'column ' + str(gain_col + 1)}."]
    if v is not None and h is not None:
        return e, v, h, np.maximum(v, h) if gain_col in (vcol, hcol) else g, notes
    if v is not None or h is not None:
        g = v if h is None else h
        # only one polarization is labeled; a total column, if there is one, gives the other
        tcol = next((j for j, c in enumerate(cols) if j not in (ang_col, vcol, hcol) and c.startswith("tot")), None)
        t = pick(tcol)
        if t is None:
            return e, v, h, g, notes
        rest = 10 * np.log10(np.maximum(10 ** (t / 10) - 10 ** (g / 10), 10 ** (FLOOR_DB / 10)))
        return (e, g, rest, t, notes) if h is None else (e, rest, h, t, notes)
    return e, None, None, g, notes


def parse(text, filename="", freq_mhz=None):
    """Free-space gain (dBi) at 0..90° elevation, 1° steps, plus what was read.

    Returns a dict: elev_deg, gain_dbi, peak_dbi, peak_deg, freq_mhz, format, notes, warnings.
    Raises PatternError with a plain-language reason when the file can't be used.
    """
    if not text or not text.strip():
        raise PatternError("The pattern file is empty.")
    got, fmt, maa_freq = None, "NEC output", None
    if maa.looks_like_maa(text):
        try:
            m = maa.model(text, freq_mhz)
        except maa.MaaError as e:
            raise PatternError(str(e))
        got, fmt = (m["elev"], m["v"], m["h"], m["tot"], list(m["notes"])), "MMANA model"
        maa_freq = m["freq_mhz"]
    else:
        got = _parse_nec(text)
    if got is None:
        got = _parse_table(text)
        fmt = "table"
    if got is None:
        raise PatternError("Couldn't find an elevation pattern in this file. Use NEC output with a "
                           "RADIATION PATTERNS table, EZNEC's far-field table, an MMANA .maa model, or two "
                           "columns: elevation in degrees and gain in dBi.")
    e, v, h, tot, notes = got
    use = h if h is not None else tot
    pol = "horizontal polarization" if h is not None else "the gain column"
    warnings = []
    use = np.maximum(np.asarray(use, float), FLOOR_DB)
    if v is not None and h is not None:
        i = int(np.argmax(tot))
        if v[i] > h[i]:
            raise PatternError(VERTICAL)
        lost = 10 * np.log10(10 ** (float(v[i]) / 10) + 10 ** (float(h[i]) / 10)) - float(h[i])
        if lost >= LEFT_OUT_DB:
            warnings.append(f"This antenna is partly vertical. Only its horizontal part is used here, which is {lost:.1f} dB "
                            "weaker than the whole signal at its strongest angle.")
    elif v is not None:
        raise PatternError(VERTICAL)
    elif h is None:
        warnings.append("This file doesn't say whether the antenna is horizontal or vertical, so the site can't check. "
                        "The results are only right for a horizontal antenna.")
    # mirror the lower half onto the upper half where only negatives are given (a horizontal
    # antenna in free space is symmetric about the horizon), then keep 0..90
    up = {round(float(x), 4): float(y) for x, y in zip(e, use) if x >= 0}
    for x, y in zip(e, use):
        if x < 0 and round(-float(x), 4) not in up:
            up[round(-float(x), 4)] = float(y)
    if not up:
        raise PatternError("The pattern has no angles above the horizon.")
    ee = np.array(sorted(up)); gg = np.array([up[x] for x in ee])
    if ee[0] > 0.5:
        raise PatternError("The pattern must start at 0° elevation (the horizon).")
    if ee[-1] < MIN_TOP_DEG:
        raise PatternError(f"The pattern stops at {ee[-1]:g}°; it needs to reach at least {MIN_TOP_DEG:g}°, "
                           "ideally 90°.")
    steps = np.diff(ee)
    if steps.max() > MAX_STEP_DEG:
        raise PatternError(f"Angles are up to {steps.max():g}° apart; use steps of {MAX_STEP_DEG:g}° or less "
                           "(1° is best).")
    pk = int(np.argmax(gg))
    if gg[pk] < -5 or gg[pk] > 25:
        raise PatternError(f"The strongest gain is {gg[pk]:.1f} dBi, which isn't a plausible free-space "
                           "gain for an HF antenna. Check the file's units.")
    if gg[0] < gg[pk] - 15 and ee[pk] > 3:
        raise PatternError(f"At 0° the gain is {gg[pk] - gg[0]:.0f} dB below the peak at {ee[pk]:g}°. That's "
                           "what a pattern over ground looks like. Model the antenna in FREE SPACE (no "
                           "ground): the terrain engine adds the ground itself.")
    if ee[pk] > 20:
        notes.append(f"The strongest free-space gain is at {ee[pk]:g}° elevation. A horizontal beam in "
                     "free space usually peaks at 0°; check the antenna is horizontal and the cut is "
                     "along the boom.")
    grid = np.arange(0, 91, 1.0)
    out = np.interp(grid, ee, gg)
    if ee[-1] < 90:
        notes.append(f"No angles above {ee[-1]:g}°; the last value is held up to 90°.")
    notes.append(f"Uses {pol}. Gain at 0°: {gg[0]:.2f} dBi; peak {gg[pk]:.2f} dBi at {ee[pk]:g}°.")
    return {"elev_deg": grid.tolist(), "gain_dbi": [round(float(x), 3) for x in out],
            "peak_dbi": round(float(gg[pk]), 2), "peak_deg": float(ee[pk]),
            "gain_0_dbi": round(float(gg[0]), 2),
            "half_power_deg": _half_power(grid, out),
            "freq_mhz": maa_freq or _freq(text), "format": fmt, "notes": notes, "warnings": warnings, "filename": filename}


def _half_power(grid, db):
    """Elevation where the free-space gain is 3 dB below its 0° value (None if it never is)."""
    below = np.flatnonzero(db <= db[0] - 3)
    return float(grid[below[0]]) if len(below) else None
