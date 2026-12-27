"""Compare terrain_lab/wave.py with the full method of moments (mom.py) at real places.

    python tools/verticalcheck/check.py 14.2 "Kansas" "Yosemite"     (MHz, then places; no places = all of them, several minutes)

Prints, for three headings together, the error in dB from 1 to 35 degrees over average soil, base at 4 ft."""

import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2])]
import mom  # noqa: E402
from terrain_lab import terrain, wave  # noqa: E402

PLACES = {"Big Spring TX": (32.2293, -101.4875), "Danbury CT": (41.43889, -73.40383), "Mount Tom CT": (41.70, -73.28), "Kansas": (38.5, -98.5),
          "Austin TX": (30.35, -97.85), "Ozarks": (36.0, -93.3), "Smokies": (35.6, -83.5), "Franklin Mountains TX": (31.9, -106.49),
          "Yosemite": (37.74, -119.6), "Iowa": (41.8, -93.2)}
ANGLES = np.array([1, 2, 3, 4, 5, 7, 9, 12, 15, 20, 25, 30, 35.0])


def db(x):
    return 20 * np.log10(np.abs(x))


f = float(sys.argv[1])
z, w = mom.src(f, 1.2)
soil = wave.impedance(f, 13, .005)
for name in sys.argv[2:] or PLACES:
    ours, full, steep = [], [], 0
    for heading in (30, 150, 270):
        d, g, _ = terrain.profile_with_provenance(*PLACES[name], heading, 2400 if f > 10 else 4000, 30.0)
        ours.append(db(wave.field(d, g, z, w, f, lambda x: np.full(len(x), soil), ANGLES)))
        full.append(db(w @ mom.solve(d, g, f, soil, ANGLES, z, cpw=9 if f > 10 else 12)[0]))
        steep = max(steep, np.abs(np.diff(g) / np.diff(d)).max())
    ours, full = np.array(ours), np.array(full)
    err, strong = np.abs(ours - full), full > full.max(1, keepdims=True) - 20
    print(f"{f:g} MHz  {name:22s} steepest slope {steep:4.2f}  rms {np.sqrt((err ** 2).mean()):.2f}  largest {err.max():.1f}"
          f"  largest within 20 dB of the peak {err[strong].max():.1f}", flush=True)
