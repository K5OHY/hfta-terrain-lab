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
  station locations over land (287 cells) and stores the result in
  `terrain_lab/data/aoa_grid.npz` (percent of open time per 1° bin, 1–40°,
  10 bands). The app interpolates between the four nearest grid cells.

## How they compare with N6BV's files

We compared our statistics with HFTA's own files for six paths (Boston to
Europe and the Far East; Dallas to Europe, the Far East and South America;
London to the USA) on all eight bands those files cover. The settings above
(3° minimum angle, MUFday weighting) were chosen because they matched best.

Across all 48 path/band pairs, the average elevation angle of our
distribution is within **2.2°** of N6BV's on average, with no overall bias
(−0.3°); the largest difference is 6.8°.

| Path | Band | Average angle, ours | N6BV | Share at 1–10°, ours | N6BV |
|---|---|---|---|---|---|
| Boston → Far East | 40m | 8.0° | 5.8° | 85% | 83% |
| Boston → Far East | 20m | 10.1° | 5.6° | 63% | 94% |
| Boston → Far East | 15m | 6.8° | 5.0° | 100% | 93% |
| Boston → Far East | 10m | 5.1° | 4.6° | 100% | 100% |
| Boston → Europe | 40m | 7.9° | 12.7° | 84% | 44% |
| Boston → Europe | 20m | 9.5° | 11.1° | 71% | 49% |
| Boston → Europe | 15m | 7.1° | 9.2° | 90% | 64% |
| Boston → Europe | 10m | 6.5° | 8.0° | 100% | 71% |
| Dallas → Europe | 40m | 9.1° | 9.9° | 79% | 61% |
| Dallas → Europe | 20m | 12.0° | 7.1° | 57% | 81% |
| Dallas → Europe | 15m | 6.9° | 7.2° | 86% | 80% |
| Dallas → Europe | 10m | 6.0° | 6.0° | 100% | 88% |
| Dallas → Far East | 40m | 8.2° | 7.9° | 82% | 66% |
| Dallas → Far East | 20m | 10.6° | 6.4° | 58% | 86% |
| Dallas → Far East | 15m | 6.4° | 6.6° | 95% | 83% |
| Dallas → Far East | 10m | 6.7° | 5.2° | 100% | 92% |
| Dallas → South America | 40m | 7.1° | 9.8° | 89% | 60% |
| Dallas → South America | 20m | 10.2° | 8.9° | 64% | 64% |
| Dallas → South America | 15m | 7.8° | 7.6° | 83% | 79% |
| Dallas → South America | 10m | 8.5° | 6.9° | 74% | 85% |
| London → USA | 40m | 8.7° | 12.9° | 77% | 42% |
| London → USA | 20m | 10.0° | 11.0° | 72% | 52% |
| London → USA | 15m | 6.5° | 9.6° | 94% | 64% |
| London → USA | 10m | 5.7° | 9.8° | 100% | 65% |

Where they differ: our 20 m distributions put more time at 10–20° than N6BV's
on long paths, and on the shorter North Atlantic paths we put more time below
10°. N6BV's files were made with an older propagation program (IONCAP) and
different receive points, and some band columns rest on few open hours (for
example Boston to Japan on 10 m), so exact agreement isn't expected. Both are
long-term averages, not forecasts of any particular day.

## Limits

- Short-path only; long-path and skewed paths are not included.
- A 10° grid: statistics change slowly with station location, but stations far
  from a grid cell over ocean use the nearest land cells.
- The score uses 1–34° as HFTA does; the card shows how much of the arrival
  time falls in that range.
- A higher Figure of Merit means more modeled gain at the angles signals use;
  it is not a guarantee of more contacts.
