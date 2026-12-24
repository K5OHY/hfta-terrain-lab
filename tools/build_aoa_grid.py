"""Build the worldwide elevation-angle statistics grid used by the app.

    python tools/build_aoa_grid.py OUT_DIR [--step 10] [--workers 4]

Writes one JSON per grid cell into OUT_DIR (so an interrupted run resumes), then
`python tools/build_aoa_grid.py OUT_DIR --pack terrain_lab/data/aoa_grid.npz`.

Add --long (and another OUT_DIR) for the long path, packed as aoa_grid_long.npz.

--missing-from GRID.npz runs only the cells that grid lacks, and with --pack adds them to it.
"""
import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import aoa_stats as a  # noqa: E402

LAT_RANGE = (-60, 80)


ITSHFBC = os.environ.get("ITSHFBC", os.path.expanduser("~/itshfbc"))


def _near_land(lat, lon, half):
    """True if there is land within +-half degrees (cells over open ocean are skipped)."""
    try:
        from global_land_mask import globe
    except ImportError:
        return True
    n = round(2 * half / 0.05)      # fine enough for small islands: Hawaii was once missed
    la = np.clip(np.linspace(lat - half, lat + half, n), -89.9, 89.9)
    lo = ((np.linspace(lon - half, lon + half, n) + 180) % 360) - 180
    L, O = np.meshgrid(la, lo)
    return bool(globe.is_land(L, O).any())


def cells(step):
    for lat in range(LAT_RANGE[0], LAT_RANGE[1] + 1, step):
        for lon in range(-180, 180, step):
            if _near_land(lat, lon, step / 2):
                yield lat, lon


def run_cell(args):
    lat, lon, out, long_path = args
    path = os.path.join(out, f"{lat:+03d}_{lon:+04d}.json")
    if os.path.exists(path):
        return path
    c = a.Criteria(**a.GRID_CRITERIA, long_path=long_path)  # min_angle applies when VOACAP runs
    res = {}
    for r in a.REGION_BOXES:
        bands, rows = a.raw_samples((lat, lon), r, itshfbc=ITSHFBC, c=c, months=a.GRID_MONTHS, rx_points=a.box_points(r))
        if len(rows) == 0:
            res[r] = None
            continue
        h = a.histogram(bands, rows, c)
        res[r] = {b: [round(float(x), 2) for x in v] for b, v in h.items()}
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"lat": lat, "lon": lon, "stats": res}, f)
    os.replace(tmp, path)
    return path


def pack(out, dest, step, base=None):
    files = sorted(f for f in os.listdir(out) if f.endswith(".json"))
    lats = list(range(LAT_RANGE[0], LAT_RANGE[1] + 1, step))
    lons = list(range(-180, 180, step))
    regions, bands = list(a.REGION_BOXES), list(a.BANDS)
    arr = np.zeros((len(lats), len(lons), len(regions), len(bands), a.MAX_ANGLE), np.uint16)
    have = np.zeros((len(lats), len(lons), len(regions)), bool)
    if base:
        z = np.load(base)
        arr, have = z["pct100"].copy(), z["have"].copy()
    for f in files:
        d = json.load(open(os.path.join(out, f)))
        i, j = lats.index(d["lat"]), lons.index(d["lon"])
        for k, r in enumerate(regions):
            s = d["stats"].get(r)
            if not s:
                continue
            have[i, j, k] = True
            for m, b in enumerate(bands):
                arr[i, j, k, m] = np.rint(np.array(s[b]) * 100).astype(np.uint16)
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    np.savez_compressed(dest, lats=np.array(lats), lons=np.array(lons), regions=np.array(regions),
                        bands=np.array(bands), pct100=arr, have=have,
                        criteria=json.dumps(a.GRID_CRITERIA), months=np.array(a.GRID_MONTHS),
                        ssn=np.array(a.SSN_LEVELS))
    print(f"packed {len(files)} cells -> {dest} ({os.path.getsize(dest)/1e6:.2f} MB)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--step", type=int, default=10)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--pack")
    ap.add_argument("--long", action="store_true")
    ap.add_argument("--missing-from")
    o = ap.parse_args()
    os.makedirs(o.out, exist_ok=True)
    if o.pack:
        pack(o.out, o.pack, o.step, o.missing_from)
    else:
        todo = [(la, lo, o.out, o.long) for la, lo in cells(o.step)]
        if o.missing_from:
            z = np.load(o.missing_from)
            done = {(int(z["lats"][i]), int(z["lons"][j])) for i, j in np.argwhere(z["have"].any(axis=2))}
            todo = [t for t in todo if t[:2] not in done]
        with ProcessPoolExecutor(o.workers) as ex:
            for n, p in enumerate(ex.map(run_cell, todo), 1):
                if n % 10 == 0:
                    print(f"{n}/{len(todo)}", flush=True)
