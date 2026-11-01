"""Compare current coarse-grid profiles to direct USGS best-available sampling.

This compares data pipelines, not measured ground truth or independent solvers.
"""
import json
from pathlib import Path
import sys
import time
import numpy as np
import requests
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import analysis
import engine
import terrain

lat, lon = 32.23338, -101.48916
URL = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/getSamples"
rows = []
for brg in [38, 152]:
    d, coarse, src = terrain.profile_with_source(lat, lon, brg, 4400, max(30.0, 4400 / 147))
    pts = [terrain.destination(lat, lon, brg, x) for x in d]
    geom = {"points": [[p[1], p[0]] for p in pts], "spatialReference": {"wkid": 4326}}
    params = dict(geometry=json.dumps(geom), geometryType="esriGeometryMultipoint",
                  interpolation="RSP_BilinearInterpolation", returnFirstValueOnly="true", f="json")
    row = {"bearing": brg, "coarse_source": src}
    t = time.perf_counter()
    try:
        r = requests.get(URL, params=params, timeout=40)
        r.raise_for_status()
        j = r.json()
        samples = j.get("samples", [])
        hh = {s["locationId"]: float(s["value"]) for s in samples}
        if len(hh) != len(d):
            raise ValueError(f"Expected {len(d)} samples, got {len(hh)}")
        native = np.array([hh[i] for i in range(len(d))])
        if not np.isfinite(native).all():
            raise ValueError("nonfinite elevation")
        row["sample_metadata"] = [{"rasterId": s.get("rasterId"), "resolution": s.get("resolution")} for s in samples[:1]]
        row["height_differences_m"] = {"tower": float(native[0]-coarse[0]), "rms": float(np.sqrt(np.mean((native-coarse)**2))),
                                        "max_abs": float(np.max(np.abs(native-coarse)))}
        row["profiles"] = {}
        for name, h in [("current_1arcsec_grid", coarse), ("direct_getSamples_bilinear", native)]:
            g = engine.pattern(d*engine.FT_PER_M, h*engine.FT_PER_M, [35], [1], 14.2, "Dipole", "Average", True)
            flat = engine.pattern(d*engine.FT_PER_M, np.full(len(d), h[0])*engine.FT_PER_M,
                                  [35], [1], 14.2, "Dipole", "Average", True)
            k = int(np.argmax(g[:138]))
            row["profiles"][name] = {"base_elevation_m": float(h[0]), "peak_dbi": float(g[k]), "peak_angle_deg": float(engine.ANGLES[k]),
                "gain_3_deg_dbi": float(g[11]), "flat_3_deg_dbi": float(flat[11]), "delta_3_deg_db": float(g[11]-flat[11]),
                "slope_1km_deg": analysis.ground_slope(d,h,1000)}
        row["elapsed_seconds"] = time.perf_counter()-t
        np.savez(Path(__file__).parent / f"usgs-profile-{brg}.npz", distances_m=d, current_m=coarse, direct_m=native)
    except Exception as e:
        row["error"] = str(e)
    rows.append(row)
(Path(__file__).parent / "usgs-profile-comparison.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
print(json.dumps(rows, indent=2))
