"""Compare our NEC Yagis and dipole with HFTA's built-in element shapes; writes a Markdown table.

HFTA models each antenna as cos(θ·60/BW) times a gain factor. This puts that next
to a NEC model of a real design of the same size, in free space and over flat
average ground at 70 ft on 20 m (stock core vs patched core with the NEC table).

Run: OPENHFTA_LIB=... python tools/antennas/compare.py > ANTENNAS_CHECK.md
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from terrain_lab import engine  # noqa: E402

HFTA = {"Dipole": ("ref_dipole", 90, 1.281), "2-el Yagi": ("ref_yagi2", 70, 1.884), "3-el Yagi": ("ref_yagi3", 65, 2.239),
        "4-el Yagi": ("ref_yagi4", 60, 2.661), "5-el Yagi": ("ref_yagi5", 55, 2.985), "6-el Yagi": ("ref_yagi6", 50, 3.548),
        "8-el Yagi": ("ref_yagi8", 45, 3.981)}


def half_power(el, db):
    i = np.flatnonzero(db <= db[0] - 3)
    return f"{el[i[0]]:.0f}°" if len(i) else "none"


def main():
    lib = json.load(open(ROOT / "terrain_lab" / "data" / "antennas.json"))
    d_ft = np.arange(0, 4410, 30) * 3.28084
    flat = np.full(len(d_ft), 300.0)
    angles = engine.ANGLES
    print("| HFTA antenna | HFTA free-space gain | NEC design | NEC free-space gain | 3 dB down: HFTA / NEC | "
          "Flat-ground peak, 70 ft, 20 m: HFTA / NEC | Difference |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    grid = np.arange(0, 91, 1.0)
    for name, (key, bw, gf) in HFTA.items():
        v = lib[key]
        nec_db = np.array(v["gain_dbi"])
        h_db = 20 * np.log10(np.maximum(np.cos(np.radians(grid) * 60 / bw), 1e-6) * gf)
        a = engine.pattern(d_ft, flat, [70], [1], 14.2, name)
        b = engine.pattern(d_ft, flat, [70], [1], 14.2, "Dipole",
                           user_amp=engine.user_table(v["elev_deg"], v["gain_dbi"]))
        ia, ib = int(np.argmax(a)), int(np.argmax(b))
        design = v["design"].get("boom_wl")
        print(f"| {name} | {h_db[0]:.2f} dBi | {'boom ' + format(design, 'g') + ' λ' if design else 'half-wave wire'} | "
              f"{nec_db[0]:.2f} dBi | {half_power(grid, h_db)} / {half_power(grid, nec_db)} | "
              f"{a[ia]:.2f} dBi at {angles[ia]:g}° / {b[ib]:.2f} dBi at {angles[ib]:g}° | {b[ib] - a[ia]:+.2f} dB |")


if __name__ == "__main__":
    main()
