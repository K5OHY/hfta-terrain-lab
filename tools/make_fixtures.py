"""Write the regression fixtures in fixtures/.

    .venv/Scripts/python.exe tools/make_fixtures.py

- fixtures/analyze/*.json: a request and the full /api/analyze response for each
  reference case (Texas and Big Spring use the terrain caches on this machine).
- fixtures/engine_fixtures.json: raw OpenHFTA core inputs (profile in feet,
  heights, phases, MHz, soil eps_r/sigma, antenna type, diffraction flag) and the
  140 outputs, so the same inputs can be replayed on another build (e.g. Linux).
- fixtures/soil_sweep.json: how the core and the >34.5 deg continuation respond
  to soil, for a flat-ground dipole.
"""

import hashlib
import json
import math
import platform
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import engine  # noqa: E402
import server  # noqa: E402

FIX = ROOT / "fixtures"
FT = engine.FT_PER_M

# Synthetic profiles, the same shapes as the 2026-11-01 audit (run_audit.py)
D = np.linspace(0, 4400, 148)
FLAT = np.full(len(D), 100.0)
TWO_RIDGES = FLAT + 35 * np.exp(-((D - 300) / 70) ** 2) + 45 * np.exp(-((D - 1300) / 110) ** 2)


def pro(d, h):
    return "meters\n" + "".join(f"{x:.3f} {y:.3f}\n" for x, y in zip(d, h))


ANALYZE_CASES = {
    "texas_38_dipole35_20m": dict(lat=32.23338, lon=-101.48916, brg=38, ant="dipole", band="20m", h_ft=35),
    "texas_152_dipole35_20m": dict(lat=32.23338, lon=-101.48916, brg=152, ant="dipole", band="20m", h_ft=35),
    "bigspring_38_dipole33_20m": dict(lat=32.23311, lon=-101.4903, brg=38, ant="dipole", band="20m", h_ft=33),
    "flat_dipole35_20m": dict(ant="dipole", band="20m", h_ft=35, profile_text=pro(D, FLAT)),
    "two_ridges_dipole35_20m": dict(ant="dipole", band="20m", h_ft=35, profile_text=pro(D, TWO_RIDGES)),
    "texas_38_3el_stack4_20m": dict(lat=32.23338, lon=-101.48916, brg=38, ant="3el", band="20m", h_ft=140, n=4),
}


def engine_case(name, d_m, h_m, heights, phases, mhz, ant, soil, diff=True):
    epsr, sigma = engine.SOIL_TYPES[soil]
    d_ft = [round(float(x) * FT, 4) for x in d_m]
    h_ft = [round(float(x) * FT, 4) for x in h_m]
    out = engine.pattern(np.array(d_ft), np.array(h_ft), heights, phases, mhz, ant, soil, diff)
    return {
        "name": name, "dist_ft": d_ft, "height_ft": h_ft, "antenna_heights_ft": heights,
        "antenna_phases": phases, "freq_mhz": mhz, "soil": soil, "soil_epsr": epsr, "soil_sigma_s_per_m": sigma,
        "antenna_type": ant, "antenna_type_code": engine.ANTENNA_TYPES[ant], "diffraction": diff,
        "angles_deg": [float(a) for a in engine.ANGLES], "pattern_db": [round(float(v), 6) for v in out],
    }


def main():
    (FIX / "analyze").mkdir(parents=True, exist_ok=True)
    for name, req in ANALYZE_CASES.items():
        res = server.analyze(server.Settings(**req))
        (FIX / "analyze" / f"{name}.json").write_text(
            json.dumps({"request": req, "response": res}, indent=1, default=float), encoding="utf-8", newline="\n")
        s = res["summary"]
        print(f"{name}: peak {s['peak']} flat {s['flat_peak']} source {res['source']}")

    tx_d, tx_h, *_ = server._profile(32.23338, -101.48916, 38.0, 4400.0)
    cases = [
        engine_case("flat_dipole35_20m_verypoor", D, FLAT, [35], [1], 14.2, "Dipole", "Very poor"),
        engine_case("flat_dipole35_20m_average", D, FLAT, [35], [1], 14.2, "Dipole", "Average"),
        engine_case("flat_dipole35_20m_saltwater", D, FLAT, [35], [1], 14.2, "Dipole", "Salt water"),
        engine_case("two_ridges_dipole35_20m", D, TWO_RIDGES, [35], [1], 14.2, "Dipole", "Average"),
        engine_case("two_ridges_dipole35_20m_nodiff", D, TWO_RIDGES, [35], [1], 14.2, "Dipole", "Average", diff=False),
        engine_case("texas38_dipole35_20m", tx_d, tx_h, [35], [1], 14.2, "Dipole", "Average"),
        engine_case("texas38_3el_stack4_20m", tx_d, tx_h, [35, 70, 105, 140], [1, 1, 1, 1], 14.2, "3-el Yagi", "Average"),
        engine_case("flat_2el_pair_out_of_phase_40m", D, FLAT, [40, 80], [1, -1], 7.1, "2-el Yagi", "Poor"),
        engine_case("flat_dipole60_160m", D, FLAT, [60], [1], 1.83, "Dipole", "Average"),
        engine_case("falling2deg_6el_10m", D, FLAT - D * math.tan(math.radians(2)), [50], [1], 28.4, "6-el Yagi", "Good"),
    ]
    dll = engine._find_lib()
    meta = {
        "library": Path(dll).name, "library_sha256": hashlib.sha256(Path(dll).read_bytes()).hexdigest(),
        "platform": platform.platform(), "machine": platform.machine(), "python": platform.python_version(),
        "numpy": np.__version__,
        "notes": "dist_ft/height_ft start at the tower (index 0 = DG0(1) in the core). Phases: 1 = 0 deg, -1 = 180 deg. "
                 "Outputs are the core's 140 bins at 0.25-35 deg; the first two bins are forced to -30 dB by the core.",
    }
    (FIX / "engine_fixtures.json").write_text(json.dumps({"meta": meta, "cases": cases}, indent=1), encoding="utf-8", newline="\n")
    print(f"engine_fixtures.json: {len(cases)} cases")

    # Soil response: core (OpenHFTA) vs the >34.5 deg continuation, flat ground
    A = server.ANGLES
    sweep = []
    for soil in engine.SOIL_TYPES:
        g, f, _ = server._full(tuple(D), tuple(FLAT), (35.0,), (1,), 14.2, "dipole", soil, True, 0.0)
        pick = {a: round(float(f[int(round(a * 4)) - 1]), 3) for a in (3, 10, 30, 45, 60, 90)}
        sweep.append({"soil": soil, "flat_dbi": pick})
    (FIX / "soil_sweep.json").write_text(json.dumps(
        {"case": "flat ground, dipole 35 ft, 14.2 MHz; 3/10/30 deg from OpenHFTA, 45/60/90 from the continuation",
         "rows": sweep}, indent=1), encoding="utf-8", newline="\n")
    for r in sweep:
        print(f"soil {r['soil']:12s} {r['flat_dbi']}")


if __name__ == "__main__":
    main()
