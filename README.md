# HF Terrain Lab

A browser-based HF terrain analysis tool for horizontally polarized antennas. Click your tower on a map, pick an antenna, band and height, and see how the ground along the beam heading changes the elevation pattern compared with flat ground. Up to 34.5° elevation it gives the same numbers as N6BV's HFTA (High Frequency Terrain Assessment): checked side by side against the original HFTA engine on 1,508 cases, the largest difference was 0.09 dB ([VALIDATION.md](VALIDATION.md)). You don't need to build a terrain profile by hand. It fetches the elevation data for you.

By Tim, K5OHY.

## What it does

- **Station:** you can find your site by grid square (e.g. `EM12kp`), address, ZIP or lat/lon, and then drag the pin to the tower base.
- **Antennas:** a dipole or generic 2–8 element Yagis, single or stacked up to 4 high (fed in phase), on 160–10 m or at an exact frequency.
- **Results:** a polar or rectangular elevation pattern, terrain vs flat ground, the main lobes, deep nulls, and a gain table at selected angles.
- **Site score:** HFTA's Figure of Merit, which weights the pattern by how often signals arrive at each angle on the path to Europe, Japan, South America, South Asia, southern Africa, the Pacific or the USA, for any location in the world. Shown with the arrival-angle chart and as terrain vs flat ground ([AOA_STATS.md](AOA_STATS.md)).
- **Best height for the path:** the site score at about 25 heights, over your terrain and flat ground, with the heights that come within 0.5 dB of the best.
- **Long path:** a button beside Quick aim turns the antenna the other way around the world and scores it with long-path arrival angles.
- **Plan my station:** one tower height scored on every band and toward every region you pick, over the real terrain in each direction. It names the lowest height whose average is within 1 dB of the best, and shows what each path gives up. Click a cell to open that path.
- **Compare setups:** saved setups are drawn on the pattern and on the arrival-angle chart, each with its Figure of Merit.
- **Terrain profile chart:** the ground slice along the heading.
- **All around the tower:** a sweep every 5° (72 headings) that shows where your terrain helps or hurts at each elevation angle.
- **More antennas:** besides HFTA's dipole and 2- to 8-element Yagis, the list has an inverted V, a delta loop fed at the bottom, Moxon, 2- and 3-element quads, a log-periodic, and 7- and 10-element long-boom Yagis. Each is our own NEC model in free space, shown with its gain ([ANTENNAS.md](ANTENNAS.md), which also compares HFTA's built-in shapes with NEC models).
- **Your own antenna:** pick "Your antenna (import a pattern)" and load its free-space elevation pattern from EZNEC (far-field table), 4nec2 or any NEC program (the `.out` file), or a two-column table. The terrain engine then uses that pattern instead of HFTA's built-in Yagi shape. Patterns modeled over ground are refused, since the engine adds the ground itself. This runs on a patched copy of the OpenHFTA core (`tools/userpat/`): the validated core is untouched and still serves every built-in antenna, and when the patched core is fed HFTA's own built-in shape it reproduces HFTA's result within 0.001 dB (`test_patterns.py`). On a local install, run `tools/userpat/build.sh openhfta openhfta` to enable it.
- **HFTA `.PRO` upload:** analyze a profile file instead of a map location. The page shows the units, size, spacing and height range it read, flags likely problems (no units line, very short, uneven spacing, more points than the engine takes), and gives you a cleaned copy in meters to load into HFTA.
- **How solid is this result?** A data quality summary (elevation source, fallback, spacing, points used, largest change from reducing the profile) and a sensitivity check that re-runs the result with the heading 1° either side, the tower 15 m forward or back, the antenna 1 ft lower or higher (N6BV's own check for a height that reads wrong), and the engine given half the points. It tells you whether the terrain data supports the result or whether to read it as a range.
- **Exports:** the pattern as CSV and the terrain profile as an HFTA `.PRO` file, so you can load the same profile into the original HFTA. You can also share a link to any result.

## Engine and limits

Calculations up to 34.5° elevation use the **[OpenHFTA](https://github.com/RioDXGroup/openhfta)** core from RioDXGroup. It's an open-source rebuild of HFTA's YTWCore; side by side with the original engine it agrees within 0.1 dB ([VALIDATION.md](VALIDATION.md)). This app uses upstream commit `7d62e86` without changes. OpenHFTA is released under the BSD Zero Clause License.

- **Horizontal polarization only,** as in HFTA. Verticals are not offered.
- **0.25–34.5° is OpenHFTA.** Above that, the app draws an experimental two-ray continuation (dotted, marked ≈). It hasn't been validated against HFTA or measurements. For low antennas the main lobe often falls in that range.
- **Generic antenna patterns.** An element count doesn't describe any manufacturer's design.
- **A single 2-D slice of terrain per heading.** Buildings, trees, other antennas and local ground conditions aren't modeled.

See [ACCURACY.md](ACCURACY.md) for what has and hasn't been verified, and [BASELINE.md](BASELINE.md) for the recorded reference results.

## Terrain data

- **United States:** USGS 3DEP elevation on a 1 arc-second (~30 m) grid, read from the files USGS publishes on Amazon S3, or from its live elevation service where there is no file.
- **Canada:** the Medium Resolution Digital Elevation Model (MRDEM), Canada's own 30 m bare-ground map, read from the file Canada publishes on Amazon S3.
- **Elsewhere:** AWS Terrain Tiles, a free worldwide blend of sources such as SRTM, EU-DEM and national datasets. The US and Canada also fall back to these if their own maps don't respond.
- **Profile sampling:** each profile runs 4.4 km from the tower at 30 m spacing (148 points, the most the core takes). You can change the distance under More settings.

## Hosted version

The app runs on [Google Cloud Run](https://cloud.google.com/run) at **https://hfta-lab.web.app**. Firebase Hosting serves the page's files there and passes calculations on to the Cloud Run service (`firebase.json`). Every push to `main` goes live there through the **Deploy to Google** GitHub action (`.github/workflows/deploy-google.yml`). After about 15 minutes without visitors it goes to sleep, and the next visit takes several seconds longer to load.

The earlier copy on [Render](https://render.com) (free plan, `render.yaml`) still updates from `main` too.

The Docker build compiles OpenHFTA for Linux from the pinned upstream commit. The build fails unless that engine reproduces the recorded test fixtures exactly. The **Linux build** GitHub check runs the same build on every push.

## Run it locally

Windows, with Python 3.12+ and a gfortran compiler (e.g. WinLibs):

```powershell
git clone https://github.com/RioDXGroup/openhfta openhfta
cd openhfta; git checkout 7d62e863f1d27372c97df3ac6ef53092fb58bd50; mingw32-make; cd ..
python -m venv .venv
.venv\Scripts\pip install -r requirements-deploy.txt
.venv\Scripts\python server.py
```

Then open http://localhost:8502. Once it's set up, `Open HFTA.cmd` starts the server and opens the browser.

### Analyze an area (your own computer only)

On Linux, `setup.sh` also sets up a page that scores every spot in an area you draw, anywhere in the world: open http://localhost:8502/area. It uses all your processor cores, so the hosted site doesn't have it. On Debian or Ubuntu, install what it needs first:

```bash
sudo apt install git make gcc gfortran python3-venv
```

Elevation comes from the best map that covers the area: Canada's MRDEM, USGS, France's IGN, then the worldwide GEDTM30 estimate, and Copernicus only where nothing else has data. The last two carry a warning with how far off a score could be; the numbers are explained in `terrain_lab/area.py`. **See it in 3D** on a finished area lays the scores or a satellite photo over the land, with the best and worst spots marked. **3D print** in that view (or **3D print it** under the results) downloads the land as an STL file for a 3D printer, as a square block or as the shape you drew on a square plate (`static/stl.js`, the same file as in POTA Terrain). Click any spot, in 3D or on the map, to score it toward each part of the world. Downloaded ground is kept in `~/.cache/hf-terrain-lab`, finished areas in `~/.local/share/hf-terrain-lab`.

With Docker (any OS):

```bash
docker build -t hfta-terrain-lab .
docker run -p 10000:10000 hfta-terrain-lab
```

Then open http://localhost:10000.

Tests: `python -m unittest test_planning test_fixtures test_terrain_pipeline test_aoa test_aoa_tools test_station_plan test_area test_stl`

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
