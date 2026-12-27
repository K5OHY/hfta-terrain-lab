# The experimental vertical

A quarter-wave vertical over real terrain, 40 to 10 m. It stays locked on the page until you've read a warning, because
**it has not been checked on the air**, and because HFTA, which the rest of this app is checked against, does horizontal antennas only.

## What the numbers are made of

- **Antenna, radials and soil:** NEC-2 results from [Antenna Bench](https://github.com/K5OHY/antenna-bench): base on the ground or 1, 4 or 8 ft up;
  2 to 32 radials; poor (εr 5, 1 mS/m), average (13, 5), very good (20, 30) or salt water. `tools/antennas/verticals.py` makes the data file.
- **USDA soil estimate (US only, optional):** `static/soil.js` looks up the USDA soil survey at the spot and works out ground constants the way
  K5OHY's [Ground Constants](https://k5ohy.github.io/Ground_Constants/) page does, for the band and for ground from bone dry to saturated.
  The radial loss is then read between Antenna Bench's four soils. The estimate itself has not been checked against measured ground.
- **Pseudo-Brewster angle (PBA):** where flat ground with these constants reflects a vertically polarized wave most weakly, from the Fresnel
  reflection coefficient. It is shown for information; the curves use the full calculation.
- **Land:** `terrain_lab/wave.py`, our own two-dimensional solution of the wave over the elevation profile. Nothing is taken from another program.
- **Salt water:** found along the heading where the elevation map is dead level, or below zero, beside the sea. Lakes and rivers count as land.

Over level ground the result is Antenna Bench's pattern. Over terrain it is that plus what the wave model says the land changes.

## Checks (1 to 35 degrees)

| Against | Result |
|---|---|
| The exact two-ray formula, level ground, four soils, three bands | within 0.15 dB |
| The exact answer for a half-round hill on a perfect conductor | within 0.8 dB |
| A full method of moments (`tools/verticalcheck`), three headings each at Kansas, Iowa, Danbury CT, Mount Tom CT, Big Spring TX, Austin TX; 40 and 20 m | rms 0.03 to 0.25 dB, largest 0.9 dB |
| The same in the Ozarks, the Smokies and the Franklin Mountains | largest 0.5 to 3.2 dB within 20 dB of the peak, up to 8 dB in weaker directions |
| The same in Yosemite Valley, beside cliffs | wrong by 8 to 13 dB even where strong. The page warns on land this steep |
| LU5DX Terrain Analyzer's own full-wave program, run side by side: shores, a bluff, slopes, Big Spring; 40, 20 and 10 m | rms 0.03 to 0.8 dB |
| Radial loss for soils between Antenna Bench's four, against new NEC-2 runs: 7 soils, 40, 20 and 10 m, up to 34 degrees | base raised 1 to 8 ft: within 0.5 dB, except 1.1 dB at 8 ft on 10 m over very salty soil; on the ground: within 0.6 dB with 16 radials, 1.4 dB with 2 |
| The same for soil much poorer than "very poor" (εr 3.5, 0.3 mS/m) | too strong by up to 1 dB raised, 3 dB with 2 radials on the ground |
| The USDA estimate against the Ground Constants page, live lookups (`tools/soilcheck`) | the same numbers |

The method of moments shares our soil model and the two-dimensional view, so agreeing with it checks the sums, not the assumptions.

## What it leaves out

- Your real soil, which is the biggest unknown, and any change of soil along the way.
- Hills to the side: land is treated as ridges square to the heading. The land behind the antenna is taken as level, as in HFTA.
- Trees, buildings, feed-line current, and how the slope under the radials changes them.
- Above 60 degrees the numbers are rough. On sloping land they were off by 1 to 3 dB or more.
- One or two radials lying on the ground are the least certain setups.
