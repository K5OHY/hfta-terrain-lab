# HF Terrain Lab

See how the land around you helps or hurts your HF signal. Click a spot on a map, pick an antenna, band and height, and HF Terrain Lab shows what the ground does to your signal in the direction you aim, compared with flat ground.

**Made for horizontal antennas:** dipoles, other wires strung level, and Yagis. Terrain matters for a vertical too, but so does the soil around it, so the main results can't tell you how a vertical will do. There's an [experimental vertical](VERTICALS.md) you can unlock.

**Try it now: https://hfta-lab.web.app** (nothing to install)

![One spot in the Guadalupe Mountains of Texas, aimed at the Pacific: the land adds 9.8 dB over flat ground](docs/one-spot.jpg)

Up to 34.5° elevation it gives the same numbers as N6BV's HFTA (High Frequency Terrain Assessment): checked side by side against the original HFTA engine on 1,508 cases, the largest difference was 0.09 dB ([VALIDATION.md](VALIDATION.md)). You don't need to build a terrain profile by hand. It gets the elevation data for you, anywhere in the world.

By Tim, K5OHY.

## Which way does your land favor?

Check all 72 directions at once. Bars pointing outward mean the land helps that way.

![Every direction around the same spot, with the best and weakest directions listed](docs/every-direction.jpg)

## 3D maps of any land

Click anywhere on the map, or search for a park, a summit or a town, and turn its hills around in 3D with the satellite photo on them. **Just the 3D map** is usually ready in under a minute. **Find the best radio spots** also shows where your signal does best. This part runs on [your own computer](#run-it-on-your-own-computer): Windows, Mac or Linux.

![The Grand Canyon in 3D, drawn with the satellite photo](static/hello-3d.jpg)

## Where should you set up?

**Find the best radio spots** scores every spot around the place you click, in an area you draw, or in a park or summit you search for by its POTA, WWFF or SOTA number or its name. It starts with your best spot, and marks the best and worst places, along with any SOTA summits there and their activation zones. Pick how closely to look, from Quick to Ultra fine, and it tells you how long each one will take. It uses all of your computer's processor cores.

**Ready-made maps.** The blue dots on the map are more than 18,000 parks that [POTA Terrain](https://k5ohy.github.io/pota-terrain/) has scored already, for 20m and a dipole at 30 ft. Click one, or search for its name or number, and press **Open 3D map**. It is saved with your own maps. One check box hides the dots.

**Score the SOTA summits** makes the 3D map of an area, or of the land around one summit, and scores only the summits' activation zones, each on a fine grid of its own. A few summits take well under a minute. In the US, each summit's triangle shows who can go there: green is public land, yellow has limits, gray is probably private.

![85 square miles of the Guadalupe Mountains, 27,384 spots scored in Fine mode in about 2 minutes](docs/area-map.jpg)

See it in 3D, turn it around, and click any spot to score it toward each part of the world. Zoom in, and the app sharpens the colors there and saves them with the map, so you can start with a quick map of a big area. Turn on **Trails and camps** to see hiking trails, camping areas, peaks and water, with the satellite photo under them if you like. **Roads by score** shows the best places you can drive or hike to. You can also download the land as an STL file for a 3D printer.

![The same area in 3D, with the best spots and the ones to avoid marked](docs/area-3d.jpg)

## What it does

- **Station:** you can find your site by grid square (e.g. `EM12kp`), address, ZIP or lat/lon, and then drag the pin to the tower base.
- **Antennas:** a dipole or generic 2–8 element Yagis, single or stacked up to 4 high (fed in phase), on 160–10 m or at an exact frequency.
- **Results:** a polar or rectangular elevation pattern, terrain vs flat ground, the main lobes, deep nulls, and a gain table at selected angles.
- **Site score:** HFTA's Figure of Merit, which weights the pattern by how often signals arrive at each angle on the path to Europe, Japan, South America, South Asia, southern Africa, the Pacific or the USA, for any location in the world. Shown with the arrival-angle chart and as terrain vs flat ground ([AOA_STATS.md](AOA_STATS.md)).
- **Best height for the path:** the site score at about 25 heights, over your terrain and flat ground, with the heights that come within 0.5 dB of the best.
- **Long path:** a button beside Quick aim turns the antenna the other way around the world and scores it with long-path arrival angles.
- **Plan my station:** one tower height scored on every band and toward every region you pick, over the real terrain in each direction. It names the lowest height whose average is within 1 dB of the best, and shows what each path gives up. Click a cell to open that path.
- **Compare setups:** saved setups are drawn on the pattern and on the arrival-angle chart, each with its Figure of Merit. After you move or turn, the saved land is drawn on the terrain chart too.
- **Terrain profile chart:** the ground slice along the heading.
- **All around the tower:** a sweep every 5° (72 headings) that shows where your terrain helps or hurts at each elevation angle.
- **More antennas:** besides HFTA's dipole and 2- to 8-element Yagis, the list has an inverted V, a delta loop fed at the bottom, Moxon, 2- and 3-element quads, a log-periodic, and 7- and 10-element long-boom Yagis. Each is our own NEC model in free space, shown with its gain ([ANTENNAS.md](ANTENNAS.md), which also compares HFTA's built-in shapes with NEC models).
- **Your own antenna:** pick "Your antenna (import a pattern)" and load its free-space elevation pattern from EZNEC (far-field table), 4nec2 or any NEC program (the `.out` file), or a two-column table. The terrain engine then uses that pattern instead of HFTA's built-in Yagi shape. Patterns modeled over ground are refused, since the engine adds the ground itself. This runs on a patched copy of the OpenHFTA core (`tools/userpat/`): the validated core is untouched and still serves every built-in antenna, and when the patched core is fed HFTA's own built-in shape it reproduces HFTA's result within 0.001 dB (`test_patterns.py`).
- **HFTA `.PRO` upload:** analyze a profile file instead of a map location. The page shows the units, size, spacing and height range it read, flags likely problems (no units line, very short, uneven spacing, more points than the engine takes), and gives you a cleaned copy in meters to load into HFTA.
- **How solid is this result?** A data quality summary (elevation source, fallback, spacing, points used, largest change from reducing the profile) and a sensitivity check that re-runs the result with the heading 1° either side, the tower 15 m forward or back, the antenna 1 ft lower or higher (N6BV's own check for a height that reads wrong), and the engine given half the points. It tells you whether the terrain data supports the result or whether to read it as a range.
- **Exports:** the pattern as CSV and the terrain profile as an HFTA `.PRO` file, so you can load the same profile into the original HFTA. You can also share a link to any result.

## Engine and limits

Calculations up to 34.5° elevation use the **[OpenHFTA](https://github.com/RioDXGroup/openhfta)** core from RioDXGroup. It's an open-source rebuild of HFTA's YTWCore; side by side with the original engine it agrees within 0.1 dB ([VALIDATION.md](VALIDATION.md)). This app uses upstream commit `7d62e86` without changes. OpenHFTA is released under the BSD Zero Clause License.

- **Horizontal polarization only,** as in HFTA. There is one experimental vertical, locked until you've read how far to trust it: see [VERTICALS.md](VERTICALS.md).
- **0.25–34.5° is OpenHFTA.** Above that, the app draws an experimental two-ray continuation (dotted, marked ≈). It hasn't been validated against HFTA or measurements. For low antennas the main lobe often falls in that range.
- **Generic antenna patterns.** An element count doesn't describe any manufacturer's design.
- **A single 2-D slice of terrain per heading.** Buildings, trees, other antennas and local ground conditions aren't modeled.

See [ACCURACY.md](ACCURACY.md) for what has and hasn't been verified, and [BASELINE.md](BASELINE.md) for the recorded reference results.

## Run it on your own computer

This gets you everything above, including the **3D maps**. There is nothing else to install. You need an internet connection for the maps.

**Windows**

1. [Download HF Terrain Lab for Windows](https://github.com/K5OHY/hfta-terrain-lab/releases/latest/download/HF-Terrain-Lab-Windows.zip).
2. Right-click the zip file, choose **Extract All**, and open the `HF-Terrain-Lab` folder.
3. Double-click **HF-Terrain-Lab**. If Windows says it protected your PC, click **More info**, then **Run anyway**. It says that because the app isn't signed with a paid certificate.

**Mac** (macOS 15 or newer)

Open **Terminal**, paste this line and press Return. It downloads the app into your home folder and starts it:

```bash
cd ~ && curl -L https://github.com/K5OHY/hfta-terrain-lab/releases/latest/download/HF-Terrain-Lab-Mac.tar.gz | tar xz && ./HF-Terrain-Lab/HF-Terrain-Lab
```

If it says "Bad CPU type", your Mac has an Apple chip and needs Apple's free Rosetta first. Run `softwareupdate --install-rosetta`, then paste the line again. Apple chips take longer to score an area than Intel ones, and the first start can take half a minute.

**Linux** (Intel or AMD, Ubuntu 22.04 or newer, or similar)

```bash
cd ~ && curl -L https://github.com/K5OHY/hfta-terrain-lab/releases/latest/download/HF-Terrain-Lab-Linux.tar.gz | tar xz && ./HF-Terrain-Lab/HF-Terrain-Lab
```

Your browser opens the app by itself. It starts on the 3D maps; **One spot** at the top has the full charts for one antenna. Leave the black window open while you use it, and close it to stop. Next time, on a Mac or Linux, run `~/HF-Terrain-Lab/HF-Terrain-Lab`. Finished areas are saved, so you can open them again later.

### Update to the newest version

From version 0.9.9 on, the app says when a newer version is out and shows these steps. Your saved areas stay. Close the app first, then:

- **Windows:** delete the old `HF-Terrain-Lab` folder and [download it again](https://github.com/K5OHY/hfta-terrain-lab/releases/latest/download/HF-Terrain-Lab-Windows.zip), following the same steps.
- **Mac or Linux:** delete the `HF-Terrain-Lab` folder in your home folder, then paste the same line again.
- **Copies made with `git clone`:** in the `hfta-terrain-lab` folder, run `git pull && bash setup.sh`, then start it as usual.

The elevation comes from the best map that covers the area: Canada's MRDEM, USGS in the United States, IGN in France, then worldwide estimates. The estimates carry a warning that says how far off a score could be.

## Set it up from the code

For people who want to change it, or keep it up to date with `git pull`.

**Linux** (Debian or Ubuntu):

```bash
sudo apt install git make gcc gfortran python3-venv
git clone https://github.com/K5OHY/hfta-terrain-lab
cd hfta-terrain-lab
bash setup.sh
bash run.sh
```

**Windows:** install [Git](https://git-scm.com/download/win), [Python](https://www.python.org/downloads/) 3.12 or newer, and a gfortran compiler such as [WinLibs](https://winlibs.com). Then open Git Bash and run:

```bash
git clone https://github.com/K5OHY/hfta-terrain-lab
cd hfta-terrain-lab
bash setup.sh
```

After that, double-click `Open HFTA.cmd` to start it.

Then open http://localhost:8502.

## Credits

- **HFTA:** HFTA (High Frequency Terrain Assessment) was written by Dean Straw, N6BV, and is distributed with the ARRL Antenna Book. This app follows HFTA's method and is checked against it, but it contains no HFTA code or ARRL files. It's an independent project, not affiliated with or endorsed by ARRL or N6BV.
- **OpenHFTA core:** RioDXGroup, [github.com/RioDXGroup/openhfta](https://github.com/RioDXGroup/openhfta), BSD Zero Clause License.
- **Elevation:** USGS 3D Elevation Program; Canada's MRDEM (contains information licensed under the Open Government Licence – Canada); AWS Terrain Tiles (Mapzen/Tilezen).
- **Maps:** Esri World Imagery, USGS The National Map, OpenStreetMap, OpenTopoMap. Geocoding by OpenStreetMap Nominatim.
- **Arrival-angle statistics:** our own, computed with VOACAP using the method N6BV described for HFTA ([AOA_STATS.md](AOA_STATS.md)).
- **Hex beam model:** JN1GLB's 6-band broadband hex design (MMANA-GAL).
- **Libraries:** Plotly.js, Leaflet, FastAPI, NumPy, nec2c; Inter and IBM Plex Mono fonts. Details in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## License

MIT, see [LICENSE](LICENSE). Third-party parts keep their own licenses ([THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).

Estimates only: use it for planning and comparison, not as a guarantee of on-air performance.
