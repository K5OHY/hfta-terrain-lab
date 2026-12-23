# Baseline

Recorded 1 November 2026 on Tim's laptop, from the state committed as `c1ba436` ("Baseline before M1"). Use this to tell whether a later change altered results.

## Environment

| Item | Value |
|---|---|
| OS | Windows 11 Home 10.0.26200, x86-64 |
| Python | 3.14.7 (`.venv`) |
| Packages | numpy 2.5.3, fastapi 0.162.0, starlette 1.7.0, uvicorn 0.54.0, pydantic 2.14.2 (core 2.50.2), requests 2.34.2, pillow 12.3.0 |
| Legacy Streamlit app only | streamlit 1.64.0, plotly 7.1.0 (Python), folium 0.20.0, pandas 3.0.6 |
| Page libraries (vendored) | plotly.js 4.2.0, Leaflet 1.9.4, Inter 5.3.0 |
| Fortran compiler on this machine | GNU Fortran 16.1.0 (MinGW-W64 x86_64-ucrt-posix-seh, WinLibs) |

## OpenHFTA core

| Item | Value |
|---|---|
| Upstream | https://github.com/RioDXGroup/openhfta |
| Checked-out commit | `7d62e863f1d27372c97df3ac6ef53092fb58bd50` (4 June 2026) |
| Library | `openhfta/OpenYTWCore.dll`, 846,961 bytes, built 28 Sep 2026 |
| SHA-256 | `d8273f231c1c3234c6219c38a021077c60870704ecc79e9373e9b68e6e6ffc84` |
| Build flags (upstream Makefile) | `-O0 -g -mfpmath=387 -fexcess-precision=fast -ffast-math -fno-associative-math -fno-reciprocal-math -fcheck=all -ffree-line-length-none` |

`openhfta/` is its own git checkout and is not part of this repository. The x87 floating-point flags are deliberate (they preserve legacy numerics); a different compiler, flags or CPU architecture is a numerical change until the fixtures below say otherwise.

## Faster build used by the hosted site

`tools/fastcore` builds copies of the core that keep the tangent and cosine of an unchanged ray angle instead of working them out again at every terrain segment. Same compiler flags, same formulas, about a third of the time. `tools/fastcore/check.py` compares each copy with its stock core bit for bit; on 23 December 2026 all 2,349 cases (328,860 values, 87 profiles) were identical for both the built-in and the imported-pattern core. The Docker build repeats a shorter version of the check and fails on any difference. Where the faster copies haven't been built, such as the Windows laptop, the app uses the stock core.

## Fixtures

Regenerate with `.venv/Scripts/python.exe tools/make_fixtures.py`.

- `fixtures/engine_fixtures.json`: 10 raw core cases (inputs in feet exactly as passed to `YTWCore1`, plus the 140 outputs). Use these to compare another build, e.g. Linux, bin for bin.
- `fixtures/analyze/*.json`: request + full `/api/analyze` response for Texas 38° and 152° (dipole 35 ft, 20m), Big Spring 38° (dipole 33 ft, 20m), a flat profile, the audit's synthetic two-ridge profile, and a 3-element four-stack at Texas 38°.
- `fixtures/soil_sweep.json`: flat-ground dipole response to the eight soils.

Headline values at this baseline:

| Case | Peak | Flat-ground peak | Terrain source |
|---|---|---|---|
| Texas 38°, dipole 35 ft, 20m | 13.6 dBi at 2.0° | 7.7 at 28.5° | USGS 3DEP 1″ (cached grid) |
| Texas 152°, dipole 35 ft, 20m | 7.9 at 2.5° | 7.7 at 28.5° | USGS 3DEP 1″ |
| Big Spring 38°, dipole 33 ft, 20m | 9.8 at 3.5° | 7.6 at 30.25° | USGS 3DEP 1″ |
| Flat, dipole 35 ft, 20m | 7.7 at 28.5° | 7.7 at 28.5° | profile |
| Two ridges, dipole 35 ft, 20m | 9.2 at 34.5° | 7.7 at 28.5° | profile |
| Texas 38°, 3-el ×4 to 140 ft, 20m | 21.6 at 2.0° | 17.1 at 9.25° | USGS 3DEP 1″ |

The Texas and Big Spring cases depend on the local 3DEP cache (`~/.cache/hfta-web/3dep`); a fresh download can differ.

## Soil response at this baseline (flat ground, dipole 35 ft, 14.2 MHz)

| Soil | 3° | 10° | 30° | 45° | 60° | 90° |
|---|---|---|---|---|---|---|
| Very poor | −7.67 | 2.31 | 7.63 | 4.96 | 0.52 | −0.63 |
| Average | −7.65 | 2.33 | 7.63 | 4.92 | −1.14 | −4.54 |
| Salt water | −7.49 | 2.47 | 7.63 | 5.35 | −0.99 | −19.80 |

3–30° come from OpenHFTA; 45–90° from the continuation. The core barely responds to soil; see ACCURACY.md for why.
