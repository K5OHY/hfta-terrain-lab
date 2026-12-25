# Arrival-angle statistics and the site score

## What the site score is

HFTA's **Figure of Merit** weights an elevation pattern by how often signals on a
band actually use each elevation angle on a path, then reports one number in
dBi: `FOM = 10·log10( Σ linear gain(θ) × share(θ) )` over 1–34° (the formula
OpenHFTA reverse-engineered from HFTA; `terrain_lab/aoa.py`). The app shows the
Figure of Merit over your terrain and over flat ground, and the difference
between them as the **site score**: how much your terrain helps or hurts,
counted at the angles that matter on that path.

## Where the statistics come from

HFTA ships statistics (`.PRN` files from the ARRL Antenna Book) for a fixed
list of transmitter sites. We don't use or distribute those. Instead
`tools/aoa_stats.py` makes our own with VOACAP (`voacapl`), following the
method N6BV described for HFTA's files, for any location:

- **Paths:** from the station to a 3×3 grid of receive points across each of
  seven target regions (Europe, Japan/Far East, South America, South Asia,
  southern Africa, Australia/Pacific, USA). Receive points within 1,000 km of
  the station are skipped.
- **Times:** every hour of six months (Jan, Mar, May, Jul, Sep, Nov) at
  sunspot numbers 10, 40, 80, 120 and 170, weighted 30/20/20/20/10% to
  approximate a solar cycle.
- **Angle:** the takeoff angle of VOACAP's most reliable mode (`TANGLE`), with
  isotropic antennas at both ends so no antenna biases the mode, and VOACAP's
  usual 3° minimum takeoff angle.
- **Weighting:** each hour counts in proportion to `MUFday`, the share of days
  the band is open on that path at that hour.
- **Grid:** `tools/build_aoa_grid.py` runs this for a 10° worldwide grid of
  station locations over land, small islands included (348 cells) and stores the result in
  `terrain_lab/data/aoa_grid.npz` (percent of open time per 1° bin, 1–40°,
  10 bands). The app interpolates between the four nearest grid cells.

## Long path

The **Long path** button uses a second grid, `terrain_lab/data/aoa_grid_long.npz`, made the
same way (`tools/build_aoa_grid.py OUT_DIR --long`) with VOACAP told to go the other way around
the globe. HFTA has no long-path files, so there's nothing to compare it with. The weighting
counts an hour by how often the MUF supports the path, not by signal strength. On the long path
that matters more, because it's often too weak to use when it's in daylight: on four test paths,
keeping only the stronger hours moved the average angle on 20 m by up to 1.7°.

How much that matters was tested near Big Spring, Texas (dipole at 40 ft, 40 to 17 m, long
path to four regions, 16 cases). Counting only the strongest hours moved the site score by up
to 2.2 dB, and allowing angles below VOACAP's 3° minimum by up to 4.1 dB. Scores beyond ±1 dB
kept their sign in every case. VOACAP models plain hops only, not signals carried along the
ionosphere without touching the ground, which long path may use. No measured long-path angles
were found to check against.

## How they compare with N6BV's files

We compared our statistics with HFTA's own files for six paths (Boston to
Europe and the Far East; Dallas to Europe, the Far East and South America;
London to the USA). For the 24 path/band pairs below, the average elevation
angle of our distribution is within **1.8°** of N6BV's on average, with little
overall bias (+0.3°); the largest difference is 4.0°.

| Path | Band | Average angle, ours | N6BV | Share at 1–10°, ours | N6BV |
|---|---|---|---|---|---|
| Boston → Far East | 40m | 8.9° | 5.8° | 65% | 83% |
| Boston → Far East | 20m | 9.1° | 5.6° | 56% | 94% |
| Boston → Far East | 15m | 5.3° | 5.0° | 92% | 93% |
| Boston → Far East | 10m | 5.5° | 4.6° | 100% | 100% |
| Boston → Europe | 40m | 8.9° | 12.7° | 76% | 44% |
| Boston → Europe | 20m | 9.3° | 11.1° | 69% | 49% |
| Boston → Europe | 15m | 7.9° | 9.2° | 79% | 64% |
| Boston → Europe | 10m | 8.0° | 8.0° | 77% | 71% |
| Dallas → Europe | 40m | 10.3° | 9.9° | 69% | 61% |
| Dallas → Europe | 20m | 11.1° | 7.1° | 56% | 81% |
| Dallas → Europe | 15m | 8.4° | 7.2° | 74% | 80% |
| Dallas → Europe | 10m | 8.8° | 6.0° | 69% | 88% |
| Dallas → Far East | 40m | 8.7° | 7.9° | 67% | 66% |
| Dallas → Far East | 20m | 10.1° | 6.4° | 55% | 86% |
| Dallas → Far East | 15m | 7.2° | 6.6° | 80% | 83% |
| Dallas → Far East | 10m | 5.7° | 5.2° | 82% | 92% |
| Dallas → South America | 40m | 8.8° | 9.8° | 79% | 60% |
| Dallas → South America | 20m | 9.8° | 8.9° | 66% | 64% |
| Dallas → South America | 15m | 8.6° | 7.6° | 77% | 79% |
| Dallas → South America | 10m | 8.1° | 6.9° | 75% | 85% |
| London → USA | 40m | 9.5° | 12.9° | 71% | 42% |
| London → USA | 20m | 9.3° | 11.0° | 69% | 52% |
| London → USA | 15m | 7.1° | 9.6° | 84% | 64% |
| London → USA | 10m | 7.1° | 9.8° | 83% | 65% |

Where they differ: on 20 m to Europe and the Far East from Dallas and Boston
our averages run 3–4° higher or 2° lower than N6BV's, depending on the path,
and on the North Atlantic we put more time below 10°. N6BV's files were made
with an older propagation program (IONCAP) and different receive points, so
exact agreement isn't expected. Both are long-term averages, not forecasts of
any particular day.

### Correction, December 2026

The first version of this grid had two mistakes in how we wrote and read
VOACAP's files. Each band was given its neighbor's results (20 m used 30 m's),
because the MUF column was read as the first band. The sunspot number was one
column out of place, so VOACAP used a hundredth of it and every year looked like
a solar minimum. The two partly cancelled: the average difference from N6BV was
2.1° before and is 1.8° now. `test_aoa_tools.py` covers both.

The 3° minimum angle and the MUFday weighting were chosen with the first
version. They are VOACAP's usual settings, and were kept.

## Limits

- Skewed paths are not included, and "Every direction" and "Plan my station" use the short path only.
- A 10° grid: statistics change slowly with station location, but stations far
  from a grid cell over ocean use the nearest land cells.
- The score uses 1–34° as HFTA does; the card shows how much of the arrival
  time falls in that range.
- A higher Figure of Merit means more modeled gain at the angles signals use;
  it is not a guarantee of more contacts.
