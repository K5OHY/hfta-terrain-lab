"""Read-only numerical probes. Results are audit evidence, not app changes."""
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import sys
import time
os.environ["ENABLE_VERTICALS"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
import analysis
import engine
import highangle
import rays
import server
import terrain
import vertical

OUT = Path(__file__).parent
results = {"python": sys.version, "platform": platform.platform(), "numpy": np.__version__,
           "dll_sha256": hashlib.sha256((ROOT / "openhfta/OpenYTWCore.dll").read_bytes()).hexdigest()}
d = np.linspace(0, 4400, 148)
A = engine.ANGLES
FT = engine.FT_PER_M


def core(h, heights=(35,), phases=(1,), soil="Average", freq=14.2, move=0, diff=True):
    return engine.pattern(d * FT, np.asarray(h) * FT, heights, phases, freq, "Dipole", soil, diff, move)


def summary(g, angles):
    pk = int(np.argmax(g))
    return {"peak_dbi": round(float(g[pk]), 4), "angle_deg": float(angles[pk])}


flat = np.full(len(d), 100.)
ref = core(flat)
results["core_first_last_bins"] = {str(A[i]): round(float(ref[i]), 5) for i in [0, 1, 2, 3, 135, 136, 137, 138, 139]}
results["altitude_invariance"] = []
for alt in [0, 100, 1000, 3000]:
    g = core(np.full(len(d), float(alt)))
    results["altitude_invariance"].append({"altitude_m": alt, "max_difference_db": float(np.max(abs(g - ref)))})

results["stack_normalization"] = []
for n in [1, 2, 4]:
    g = core(flat, [35] * n, [1] * n)
    m = (A >= 1) & (A <= 34.5)
    results["stack_normalization"].append({"n": n, "expected_difference_db": 10 * math.log10(n),
        "median_difference_db": float(np.median((g - ref)[m])), "max_error_db": float(np.max(abs((g - ref)[m] - 10 * math.log10(n))))})

results["soil_sensitivity"] = []
for soil in engine.SOIL_TYPES:
    g = core(flat, soil=soil)
    results["soil_sensitivity"].append({"soil": soil, "peak": summary(g, A),
        "difference_at_3_deg": float(g[11] - ref[11]), "difference_at_30_deg": float(g[119] - ref[119])})

results["profile_resampling"] = {}
dd = np.arange(0, 4401, 1.)
hh = np.full(len(dd), 100.)
hh[107] = 130.
text = "meters\n" + "\n".join(f"{x} {y}" for x, y in zip(dd, hh))
rd, rh = terrain.parse_pro(text)
results["profile_resampling"] = {"input_points": len(dd), "output_points": len(rd),
    "input_peak_m": float(hh.max()), "output_peak_m": float(rh.max()),
    "input_horizon_deg": analysis.horizon_angle(dd, hh, 35 / FT),
    "output_horizon_deg": analysis.horizon_angle(rd, rh, 35 / FT)}

# Capture the exact arrays passed to the core for a moved tower, without changing it.
saved = engine._core
captured = {}
def recording_func(*args):
    captured["dist_ft"] = np.ctypeslib.as_array(args[0], shape=(151,)).copy().tolist()
    captured["height_ft"] = np.ctypeslib.as_array(args[1], shape=(151,)).copy().tolist()
try:
    engine._core = lambda: recording_func
    core(flat, move=100)
finally:
    engine._core = saved
nonzero_dist = [x for x in captured["dist_ft"] if x > 0]
results["move_tower_extent"] = {"expected_last_ft": float(d[-1] * FT + 100), "passed_last_ft": max(nonzero_dist),
                               "original_last_m": float(d[-1]), "lost_last_sample": bool(max(nonzero_dist) < d[-1] * FT + 99)}

results["synthetic_cases"] = []
for name, h in [("flat", flat), ("falling_2_deg", flat - d * math.tan(math.radians(2))),
                ("rising_2_deg", flat + d * math.tan(math.radians(2))),
                ("near_ridge", flat + 35 * np.exp(-((d - 300) / 70) ** 2)),
                ("two_ridges", flat + 35 * np.exp(-((d - 300) / 70) ** 2) + 45 * np.exp(-((d - 1300) / 110) ** 2))]:
    t = time.perf_counter()
    g, f, _ = server._full(tuple(d), tuple(h), (35,), (1,), 14.2, "dipole", "Average", True, 0)
    m = (server.ANGLES >= 1) & (server.ANGLES <= 10)
    results["synthetic_cases"].append({"name": name, "core_peak": summary(g[:138], server.ANGLES[:138]),
        "full_peak": summary(g, server.ANGLES), "low_mean_delta_db": float(np.mean((g - f)[m])),
        "low_power_ratio_db": float(10 * np.log10(np.mean(10 ** (g[m] / 10)) / np.mean(10 ** (f[m] / 10)))),
        "max_hi_adjacent_step_db": float(np.max(np.abs(np.diff(g[137:])))),
        "seconds": time.perf_counter() - t})

results["highangle_diffraction_switch"] = {}
ridge = flat + 100 * np.exp(-((d - 75) / 25) ** 2)
g_on, _, _ = server._full(tuple(d), tuple(ridge), (10,), (1,), 14.2, "dipole", "Average", True, 0)
g_off, _, _ = server._full(tuple(d), tuple(ridge), (10,), (1,), 14.2, "dipole", "Average", False, 0)
results["highangle_diffraction_switch"] = {"max_core_difference_db": float(np.max(abs(g_on[:138] - g_off[:138]))),
    "max_extension_difference_db": float(np.max(abs(g_on[138:] - g_off[138:]))),
    "note": "highangle._model_db has no diffraction argument; differences above the join only enter through offsets"}

results["vertical_analytical_consistency"] = []
for ant, height in [("v_qw", 0), ("v_gp", 6), ("v_hw", 12), ("v_58", 0)]:
    g, f, used, note = vertical.pattern_db(d, flat, ant, height, 14.2, 13, 0.005)
    results["vertical_analytical_consistency"].append({"antenna": ant, "max_difference_db": float(np.max(abs(g - f))),
        "flat_peak": summary(f, vertical.ANGLES), "actual_height_m": used})

results["parser_extra_columns"] = {"accepted": False}
try:
    terrain.parse_pro("meters\n0 100 ignored\n30 101 ignored\n60 100 ignored")
    results["parser_extra_columns"]["accepted"] = True
except ValueError:
    pass

results["settings_band_frequencies_mhz"] = server.BANDS
results["units_height_precision"] = {"exported_profile_m": 0.1, "returned_gain_db": 0.01,
    "displayed_gain_db": 0.1, "angle_bin_deg": 0.25, "note": "Numerical resolution is not physical accuracy."}
(OUT / "numerical-results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
print(json.dumps(results, indent=2))
