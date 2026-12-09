# Validation against original HFTA (N6BV)

Date: 2026-12-09

## What was compared

The elevation-pattern engine used by HFTA Terrain Lab (OpenHFTA's OpenYTWCore,
built for Linux exactly as the hosted app runs it) was run side by side with
the engine inside the original HFTA for Windows (`YTWCore.dll`, from the ARRL
Antenna Book software). Both received identical inputs, and every output value
was compared.

- 1,508 cases, 211,120 pattern points (140 angles each, 0.25° to 35°)
- 29 terrain profiles: HFTA's own samples (N6BV, K5MA, K5ZD, K1ZZ, K1KI, BVCAPE, FLAT)
  plus 8 real-world profiles from the OpenHFTA test set
- 80, 40, 20, 15 and 10 m
- Dipole at 40 and 70 ft, 3-el at 70 ft, 5-el at 100 ft, 8-el at 120 ft,
  3-high stack (90/60/30 ft, in phase and with the bottom antenna out of phase),
  4-high stack (120/90/60/30 ft)
- Average (5 mS/m, εr 13), poor (1 mS/m, εr 5) and salt-water ground
- Diffraction on and off

The original DLL (`YTWCore.dll`, SHA-256 `df5e4658…a1c842`) was run natively on Windows 11.
Our engine is OpenHFTA at the commit this app pins (`7d62e86`, see BASELINE.md), built
with OpenHFTA's own Makefile flags for Windows and for Linux.

## Results (original HFTA vs our engine)

| Measure | Result |
|---|---|
| Median difference | 0.0004 dB |
| 99th percentile | 0.011 dB |
| Largest difference above −15 dBi | 0.094 dB |
| Largest difference anywhere (incl. deep nulls) | 0.21 dB |
| Points differing by more than 0.5 dB | 0 of 211,120 |
| Peak gain difference (max over all cases) | 0.006 dB |
| Mean 1–10° gain difference (max over all cases) | 0.004 dB |

The Windows and Linux builds of our engine agree with each other to 0.0004 dB.

**Conclusion:** within 0.25°–35°, the hosted app's engine reproduces original
HFTA's numerical output for the same profile and settings, to well under 0.1 dB
on every case tested.

## What this does not cover

- **Terrain input.** HFTA users usually build profiles with MicroDEM; the app builds them
  automatically from USGS 3DEP or AWS terrain tiles and may reduce them to 148 points.
  Different profile data will give different results even with an identical engine.
- **Above 35°.** The app's continuation above 35° is its own model, not HFTA's.
- **Antenna patterns.** Both programs use the same generic HFTA Yagi/dipole patterns,
  not a specific commercial antenna.

## Reproducing

See [tools/hfta_compare](tools/hfta_compare/README.md). The original `YTWCore.dll`
and HFTA's sample profiles are ARRL material and are not included.
