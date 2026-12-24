"""Generate elevation-angle (arrival/takeoff angle) statistics with VOACAP.

For a transmitter location and a target region, this runs VOACAP point-to-point
predictions for every month, hour and a set of sunspot numbers spanning the
solar cycle, to several receive points in the region, using isotropic antennas
(so the antenna does not bias the mode choice). For each amateur band it tallies
the takeoff angle (TANGLE) of VOACAP's most reliable mode in each hour that the
band is open, and reports the share of open time per 1-degree elevation bin.

This follows the method N6BV described for HFTA's elevation-statistics files,
so the result can be checked against those files, but it is generated
independently and can be produced for any location.

Requires `voacapl` (https://github.com/jawatson/voacapl) and its data tree
(run `makeitshfbc` once).
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field

import numpy as np

BANDS = {"160m": 1.83, "80m": 3.65, "60m": 5.36, "40m": 7.1, "30m": 10.12,
         "20m": 14.15, "17m": 18.1, "15m": 21.2, "12m": 24.93, "10m": 28.5}

# Representative receive points for each target region (lat, lon).
REGIONS = {
    "EU": ("Europe", [(51.5, -0.1), (48.9, 2.4), (52.5, 13.4), (41.9, 12.5), (40.4, -3.7),
                      (59.3, 18.1), (52.2, 21.0), (55.8, 37.6), (60.2, 24.9), (47.5, 19.0)]),
    "JA": ("Far East", [(35.7, 139.7), (34.7, 135.5), (43.1, 141.4), (33.6, 130.4), (37.6, 127.0)]),
    "SA": ("South America", [(-23.5, -46.6), (-34.6, -58.4), (-12.0, -77.0), (4.7, -74.1),
                             (-33.4, -70.6), (10.5, -66.9)]),
    "AS": ("south Asia", [(28.6, 77.2), (19.1, 72.9), (13.1, 80.3), (13.8, 100.5), (23.8, 90.4)]),
    "AF": ("southern Africa", [(-26.2, 28.0), (-33.9, 18.4), (-17.8, 31.0), (-29.9, 31.0), (-22.6, 17.1)]),
    "OC": ("Oceania", [(-33.9, 151.2), (-37.8, 145.0), (-27.5, 153.0), (-36.8, 174.8),
                       (-31.9, 115.9), (-41.3, 174.8)]),
    "US": ("USA", [(42.4, -71.1), (40.7, -74.0), (41.9, -87.6), (32.8, -96.8), (33.7, -84.4),
                   (39.7, -105.0), (34.1, -118.2), (47.6, -122.3)]),
}

# Region boxes (lat0, lat1, lon0, lon1); receive points are a 3x3 grid in each.
REGION_BOXES = {"EU": (37, 60, -9, 30), "JA": (31, 44, 130, 142), "SA": (-35, 5, -75, -40),
                "AS": (10, 28, 72, 90), "AF": (-34, -18, 17, 32), "OC": (-38, -27, 145, 154),
                "US": (30, 47, -120, -72)}


def box_points(region, n=3):
    la0, la1, lo0, lo1 = REGION_BOXES[region]
    return [(float(la), float(lo)) for la in np.linspace(la0, la1, n) for lo in np.linspace(lo0, lo1, n)]


# The settings used for the published grid, chosen by comparison with N6BV's files
# (AOA_STATS.md): VOACAP's usual 3° minimum takeoff angle, every hour counted in
# proportion to the share of days the band is open (MUFday).
GRID_CRITERIA = dict(min_mufday=0.0, min_snr=-1e9, weight_by_mufday=True, min_angle=3.0)
GRID_MONTHS = (1, 3, 5, 7, 9, 11)


# Sunspot numbers spanning a solar cycle, with the share of cycle time near each.
SSN_LEVELS = [(10, 0.30), (40, 0.20), (80, 0.20), (120, 0.20), (170, 0.10)]

MAX_ANGLE = 40  # 1-degree bins 1..MAX_ANGLE


@dataclass
class Criteria:
    """When a band counts as open in an hour, and how the hour is weighted."""
    min_mufday: float = 0.1
    min_snr: float = 0.0       # dB, with the SYSTEM card below
    weight_by_mufday: bool = True
    power_kw: float = 1.0
    req_snr: float = 48.0      # dB-Hz (CW-ish)
    noise_dbw: float = -150.0  # 3 MHz man-made noise, "residential"/"rural" ~ -145..-150
    min_angle: float = 0.1     # VOACAP's minimum takeoff angle (degrees)
    long_path: bool = False    # the other way around the globe


def _fmt_lat(v):
    return f"{abs(v):5.2f}{'N' if v >= 0 else 'S'}"


def _fmt_lon(v):
    return f"{abs(v):6.2f}{'E' if v >= 0 else 'W'}"


def _deck(tx, rx, times, freqs, c: Criteria):
    """Input for one path at every (month, sunspot number) in `times`."""
    fr = "".join(f"{f:5.2f}" for f in freqs) + "".join(" 0.00" for _ in range(11 - len(freqs)))
    return "\n".join([
        "LINEMAX      55       number of lines-per-page",
        "COEFFS    CCIR",
        "TIME          1   24    1    1",
        "LABEL     TX                  RX",
        f"CIRCUIT   {_fmt_lat(tx[0])}   {_fmt_lon(tx[1])}    {_fmt_lat(rx[0])}   {_fmt_lon(rx[1])}  "
        + ("L     1" if c.long_path else "S     0"),
        f"SYSTEM       1. {-c.noise_dbw:3.0f}. {c.min_angle:4.2f}  90. {c.req_snr:4.1f} 3.00 0.10",
        "FPROB      1.00 1.00 1.00 0.00",
        f"ANTENNA       1    1    2   30     0.000[default/isotrope     ]  0.0{c.power_kw:10.4f}",
        "ANTENNA       2    2    2   30     0.000[default/isotrope     ]  0.0    0.0000",
        f"FREQUENCY {fr}",
        "METHOD       30    0",
        # The number must sit in columns 11-15 with its decimal point, or VOACAP reads a
        # hundredth of it; raw_samples() checks the value it echoes back.
        *(line for month, ssn in times for line in (
            f"MONTH      2026{month:5.2f}", f"SUNSPOT   {ssn:4.0f}.", "EXECUTE")),
        "QUIT",
        "",
    ])


_ROW = re.compile(r"\s(FREQ|TANGLE|MUFday|SNR)\s*$")
_SSN = re.compile(r"SSN =\s*([\d.]+?)\.?\s")


def _parse(text, nfreq):
    """Yield per-hour dicts with arrays tangle, mufday, snr (length nfreq).

    The table is fixed width: the hour in columns 1-6, then 5 columns each for the MUF and
    our frequencies. Splitting on spaces would break where wide numbers touch, and the MUF
    column must be skipped or every band gets its neighbour's values.
    """
    hours, cur = [], None
    for line in text.splitlines():
        m = _ROW.search(line)
        if not m:
            continue
        key = m.group(1)
        if key == "FREQ":
            cur = {}
            hours.append(cur)
        if cur is None:
            continue
        arr = []
        for i in range(nfreq):
            try:
                arr.append(float(line[11 + 5 * i:16 + 5 * i]))
            except ValueError:
                arr.append(np.nan)
        cur[key] = np.array(arr)
    return [h for h in hours if {"TANGLE", "MUFday", "SNR"} <= set(h)]


def _run_dir(itshfbc):
    """A private copy of the VOACAP run directory for this process (VOACAP
    writes scratch files there, so parallel runs must not share it)."""
    run = os.path.join(itshfbc, f"run_{os.getpid()}")
    if not os.path.isdir(run):
        import shutil
        shutil.copytree(os.path.join(itshfbc, "run"), run)
    return run


def _voacap(deck_text, itshfbc):
    run = _run_dir(itshfbc)
    with tempfile.NamedTemporaryFile("w", suffix=".dat", dir=run, delete=False) as f:
        f.write(deck_text)
        name = os.path.basename(f.name)
    out = name[:-4] + ".out"
    try:
        subprocess.run(["voacapl", f"--run-dir={run}", "-s", itshfbc, name, out],
                       check=True, capture_output=True, timeout=60)
        with open(os.path.join(run, out), errors="replace") as fh:
            return fh.read()
    finally:
        for n in (name, out):
            try:
                os.remove(os.path.join(run, n))
            except OSError:
                pass


def _km(p, q):
    la1, lo1, la2, lo2 = map(np.radians, (p[0], p[1], q[0], q[1]))
    x = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(x))


def raw_samples(tx, region, itshfbc=os.path.expanduser("~/itshfbc"), c: Criteria | None = None,
                bands=None, months=range(1, 13), rx_points=None, min_km=1000.0):
    """All (band, tangle, mufday, snr, weight_ssn) samples for tx -> region."""
    c = c or Criteria()
    bands = bands or list(BANDS)
    freqs = [BANDS[b] for b in bands]
    rows = []
    pts = [p for p in (rx_points or REGIONS[region][1]) if _km(tx, p) >= min_km]
    for rx in pts:
        times = [(month, ssn) for month in months for ssn, _ in SSN_LEVELS]
        text = _voacap(_deck(tx, rx, times, freqs, c), itshfbc)
        used = [round(float(v)) for v in _SSN.findall(text)]
        hours = _parse(text, len(freqs))
        if set(used) != {ssn for _, ssn in times} or len(hours) != 24 * len(times):
            raise RuntimeError(f"VOACAP ran {len(hours)} hours at sunspot numbers {sorted(set(used))}")
        for n, h in enumerate(hours):
            w = SSN_LEVELS[(n // 24) % len(SSN_LEVELS)][1]
            for i, b in enumerate(bands):
                rows.append((i, h["TANGLE"][i], h["MUFday"][i], h["SNR"][i], w))
    return bands, np.array(rows, dtype=float)


def histogram(bands, rows, c: Criteria | None = None):
    """Percent of open time per 1-degree bin (1..MAX_ANGLE) for each band."""
    c = c or Criteria()
    out = {}
    for i, b in enumerate(bands):
        r = rows[rows[:, 0] == i]
        ok = np.isfinite(r[:, 1]) & (r[:, 2] >= c.min_mufday) & (r[:, 3] >= c.min_snr)
        wt = r[ok, 4] * (r[ok, 2] if c.weight_by_mufday else 1.0)
        ang = np.clip(np.rint(r[ok, 1]), 1, MAX_ANGLE).astype(int)
        hist = np.bincount(ang, weights=wt, minlength=MAX_ANGLE + 1)[1:]
        tot = hist.sum()
        out[b] = (hist / tot * 100.0) if tot > 0 else hist
    return out


def read_prn(path):
    """Read an HFTA .PRN statistics file -> {band: percent array (1..N deg)}."""
    lines = [l.rstrip("\r\n") for l in open(path, errors="replace")]
    hdr = lines[1].split()[1:]
    data = [l.split() for l in lines[2:] if l.strip()]
    out = {}
    for j, b in enumerate(hdr):
        v = np.zeros(MAX_ANGLE)
        for row in data:
            a = int(float(row[0]))
            if 1 <= a <= MAX_ANGLE:
                v[a - 1] = float(row[j + 1])
        out[b] = v
    return lines[0].strip(), out
