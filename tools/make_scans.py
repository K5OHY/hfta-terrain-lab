"""Makes static/scans.json: where USGS's public laser scans are, for static/scan.js. Needs shapely.

    curl -O https://raw.githubusercontent.com/hobuinc/usgs-lidar/master/boundaries/resources.geojson
    python tools/make_scans.py resources.geojson

Each scan: [name, year, outlines as flat lists of longitude and latitude in hundredths of a degree]. The outlines are rough, so scan.js looks for points before it trusts one.
"""

import json
import re
import sys
from pathlib import Path

from shapely.geometry import shape


def year(name):
    m = re.search(r"(?:19|20)\d\d", name)
    if m:
        return int(m[0])
    m = re.search(r"_[A-D](\d\d)$", name)
    return 2000 + int(m[1]) if m else 2000


out = []
for f in json.loads(Path(sys.argv[1]).read_text())["features"]:
    g = shape(f["geometry"]).buffer(.02).simplify(.04)
    out.append([f["properties"]["name"], year(f["properties"]["name"]), [[round(v * 100) for p in q.exterior.coords[:-1] for v in p] for q in getattr(g, "geoms", [g])]])
out.sort(key=lambda s: (-s[1], s[0]))
to = Path(__file__).resolve().parent.parent / "static/scans.json"
to.write_text(json.dumps(out, separators=(",", ":")))
print(len(out), "scans,", to.stat().st_size, "bytes")
