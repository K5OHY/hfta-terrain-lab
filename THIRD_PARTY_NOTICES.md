# Third-party notices

HF Terrain Lab's own code is under the MIT License ([LICENSE](LICENSE)). These parts come from others and keep their own licenses.

## Included in this repository

| Component | Where | License |
| --- | --- | --- |
| Leaflet 1.9.4 (Vladimir Agafonkin, CloudMade) | `static/vendor/leaflet/` | BSD 2-Clause; notice kept in `leaflet.js` |
| three.js r180 with its OrbitControls and wide lines (three.js authors) | `static/vendor/three/` | MIT, [three-LICENSE.txt](static/vendor/three/three-LICENSE.txt) |
| Manifold 4.0.0 (The Manifold Authors) | `static/vendor/manifold/` | Apache-2.0, [LICENSE](static/vendor/manifold/LICENSE) |
| laz-perf 0.0.7 (Howard Butler, Hobu, Inc. and contributors) | `static/vendor/laz-perf/` | Apache-2.0, [LICENSE](static/vendor/laz-perf/LICENSE) |
| Plotly.js 4.2.0 (Plotly, Inc.) | `static/vendor/plotly.min.js` | MIT; notice kept in the file |
| Inter typeface (The Inter Project Authors) | `static/vendor/fonts/inter-*.woff2` | SIL Open Font License 1.1, [Inter-OFL.txt](static/vendor/fonts/Inter-OFL.txt) |
| IBM Plex Mono typeface (IBM Corp.) | `static/vendor/fonts/ibm-plex-mono-*.woff2` | SIL Open Font License 1.1, [IBM-Plex-Mono-OFL.txt](static/vendor/fonts/IBM-Plex-Mono-OFL.txt) |

## Used but not included

| Component | How it's used | License |
| --- | --- | --- |
| [OpenHFTA](https://github.com/RioDXGroup/openhfta) (RioDXGroup) | Cloned and built at a pinned commit by the Dockerfile; `tools/userpat/` patches a second copy for imported patterns | BSD Zero Clause (0BSD) |
| [nec2c](https://packages.debian.org/nec2c) | Installed from Debian and run as a separate program to compute antenna patterns | GPL-2.0 (not linked into this app) |
| Python packages in `requirements*.txt` (FastAPI, NumPy, etc.) | Installed by pip | Their own open-source licenses |
| `tools/areacore/hfta.c`, a C port of the OpenHFTA core | In this repository, built by `setup.sh` | Port by K5OHY (MIT) of 0BSD code |

## In the ready-to-run downloads

The downloads also hold what the app needs to run: Python, the packages above, OpenHFTA, GCC's Fortran and C runtime libraries (GPL with the GCC Runtime Library Exception), and the map-reading libraries that come with rasterio, such as GDAL and PROJ (MIT) and GEOS (LGPL-2.1, a separate library file that can be replaced). License texts are in the `licenses` folder of the download, and GDAL's full list is in `_internal/rasterio/gdal_data/LICENSE.TXT`. They are packed with PyInstaller (GPL-2.0 with an exception for the programs it packs).

## Data and services

- **Elevation:** USGS 3D Elevation Program (public domain); Canada's MRDEM, Natural Resources Canada (contains information licensed under the Open Government Licence – Canada); AWS Terrain Tiles (Mapzen/Tilezen, see their attribution terms).
- **Elevation for "Analyze an area"** (downloaded on your computer, not stored here): MRDEM, Natural Resources Canada (Open Government Licence – Canada); RGE ALTI, IGN (Licence Ouverte 2.0); GEDTM30, OpenGeoHub (CC BY 4.0); Copernicus DEM GLO-30 and GLO-90 (© DLR e.V. and © Airbus Defence and Space GmbH, provided under COPERNICUS by the European Union and ESA). Land cover: ESA WorldCover 2021 (CC BY 4.0).
- **Outline of Canada** (`terrain_lab/data/canada.json`): simplified from Natural Earth (public domain).
- **Where the sea is** (`terrain_lab/data/sea.npz`, made by `tools/make_sea.py`): Natural Earth 1:10m ocean (public domain). The shoreline itself comes from ESA WorldCover, above.
- **Map tiles:** Esri World Imagery, USGS The National Map, OpenStreetMap contributors (ODbL), OpenTopoMap (CC-BY-SA). Shown with attribution on the map.
- **Trails, camping areas, peaks and water** in "Analyze an area": OpenStreetMap contributors (ODbL), asked live from the public Overpass servers (`static/trails.js`).
- **Buildings** in the 3D view and in 3D prints: Overture Maps Foundation, from OpenStreetMap contributors, Microsoft, Google, Esri and others (ODbL), read live from Overture's public files on Amazon (`static/buildings.js`). Prints made with them need the same credit.
- **Roof and stadium shapes:** USGS 3D Elevation Program laser scans (public domain), read live from the public `usgs-lidar-public` files on Amazon (`static/scan.js`). Where the scans are (`static/scans.json`, made by `tools/make_scans.py`): simplified from [hobuinc/usgs-lidar](https://github.com/hobuinc/usgs-lidar).
- **Geocoding:** OpenStreetMap Nominatim.
- **World map outline** (`static/vendor/world.json`, drawn by `static/azimap.js` beside Aim at): simplified from Natural Earth (public domain).
- **Arrival-angle statistics** (`terrain_lab/data/aoa_grid.npz`, and `aoa_grid_long.npz` for the long path): computed by this project with VOACAP (`tools/build_aoa_grid.py`). They are not N6BV's `.PRN` files; those were used only for the comparison in [AOA_STATS.md](AOA_STATS.md).
- **Hex beam patterns:** computed in nec2c from MMANA-GAL models (JN1GLB's 6-band broadband hex and a 40 m hex). Only the computed patterns are stored, not the model files.

## Not included

No ARRL material is in this repository: not the original HFTA program, its `YTWCore.dll`, its sample `.PRO` profiles, its `.PRN` statistics files or its manual. The comparison harness in `tools/hfta_compare/` needs your own licensed copy of HFTA to run.
