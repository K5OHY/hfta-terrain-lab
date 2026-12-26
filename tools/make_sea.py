"""Make terrain_lab/data/sea.npz, a coarse worldwide map of the sea (1/50 degree, one bit a cell, from the north-west corner).

    python tools/make_sea.py ne_10m_ocean.geojson

The input is Natural Earth's 1:10m ocean, public domain:
https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_10m_ocean.geojson
"""
import json
import sys
from pathlib import Path

import numpy as np
from rasterio.features import rasterize
from rasterio.transform import from_origin

shapes = [f["geometry"] for f in json.load(open(sys.argv[1]))["features"]]
m = rasterize(shapes, (9000, 18000), transform=from_origin(-180, 90, .02, .02), dtype=np.uint8)
f = Path(__file__).resolve().parent.parent / "terrain_lab" / "data" / "sea.npz"
np.savez_compressed(f, bits=np.packbits(m), shape=m.shape)
print(f, f.stat().st_size, "bytes,", round(float(m.mean()), 3), "of the grid is sea")
