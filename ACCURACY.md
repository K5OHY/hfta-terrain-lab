# HFTA Terrain Lab: what is verified

The app uses the bundled OpenHFTA core for generic horizontal dipoles and Yagis. It is independent of antenna brand. A generic element count does not describe a specific manufacturer's antenna. Within 0.25–34.5° the engine matches the original HFTA engine (`YTWCore.dll`) to within 0.1 dB on 1,508 cases; see [VALIDATION.md](VALIDATION.md). No equivalence with JK ALHP, NEC or field measurements is claimed.

## Calculation ranges

- 0.25–34.5°: existing OpenHFTA output, unchanged. Peak cards search the full 0.25–90° range; a peak above 34.5° comes from the experimental continuation and is marked ≈.
- 34.75–90°: the pre-existing experimental ray-model extension. Displayed as dotted curves in the polar chart, shaded in the rectangular chart, and marked ≈ in tables. This continuation has not been independently validated. A smooth join does not establish physical accuracy.
- Vertical antennas: the pre-existing experimental model at all angles. No measured radial efficiency, near-field ground loss or feed-system model is included. These results should be used for exploration rather than absolute gain predictions.

The final two OpenHFTA bins are replaced by the existing experimental continuation. Their previous description as proven engine defects was too strong: a conclusive diagnosis requires comparison with the original program and investigation of the engine's output treatment.

## Terrain

USGS 3DEP is requested on a one-arc-second output grid; this does not ensure the same underlying DEM edition or processing as another program. AWS Terrain Tiles are used as fallback. A one-arc-second grid is approximately 31 m north–south; east–west spacing depends on latitude. The terrain is a two-dimensional cross-section, not a complete three-dimensional environment.

Uploaded profiles are checked for finite numbers, a zero starting distance and increasing distances. Files longer than 148 points are resampled across their full distance instead of being silently truncated. Small features can be lost through resampling.

## Verification performed

`test_planning.py` verifies unchanged core output through 34.5°, flat-terrain consistency, separation of experimental peaks from headline results, four-antenna stacks, invalid input handling and preservation of complete uploaded profiles. These are regression and consistency checks, not independent electromagnetic validation.

## Differences from the reference tool

JK's published explanation describes its own brand-specific free-space patterns and precomputed VOACAP arrival-angle data. This app has generic antenna models. Its site score uses our own VOACAP arrival-angle statistics, compared with N6BV's HFTA files in [AOA_STATS.md](AOA_STATS.md). The adjustable angle windows remain comparison tools; they are not predictions of arrival angles, band openings or contacts.

Reference: https://jkantennas.com/jk-tools/alhp/
Core: https://github.com/RioDXGroup/openhfta

## Further accuracy work

The engine comparison with original HFTA is done (VALIDATION.md). Still open: comparison with an independent solver or measurements. Include flat terrain, known slopes, blocked horizons, null locations and stacks. For custom commercial antennas, obtain modeled or measured patterns with permission; a brand name alone is insufficient.
