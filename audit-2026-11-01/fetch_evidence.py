"""Fetch a bounded set of public reference pages and compare USGS sampling methods."""
import io
import json
from pathlib import Path
import re
import sys
import numpy as np
from PIL import Image
import requests

OUT = Path(__file__).parent
ROOT = OUT.parent
sys.path.insert(0, str(ROOT))
import terrain

PAGES = {
    "jk-alhp": "https://jkantennas.com/jk-tools/alhp/",
    "hfta-x-about": "https://hfta.ea5ra.com/about",
    "tera-mom": "https://www.k6tu.net/2026/08/10/tera-new-release-method-of-moments/",
    "tera-dem": "https://www.k6tu.net/2026/09/26/new-digital-elevation-model-for-non-us-locations/",
}
fetched = {}
for key, url in PAGES.items():
    try:
        r = requests.get(url, timeout=25)
        r.raise_for_status()
        (OUT / (key + ".html")).write_text(r.text, encoding="utf-8")
        fetched[key] = {"url": url, "status": r.status_code, "bytes": len(r.content)}
    except Exception as e:
        fetched[key] = {"url": url, "error": str(e)}

base = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer"
lat, lon = 32.23338, -101.48916
points = [(lat, lon)] + [terrain.destination(lat, lon, 38, d) for d in [30, 60, 120, 300]]
geom = {"points": [[p[1], p[0]] for p in points], "spatialReference": {"wkid": 4326}}
usgs = {"points_lat_lon": points}
try:
    params = dict(geometry=json.dumps(geom), geometryType="esriGeometryMultipoint", returnFirstValueOnly="true", f="json")
    r = requests.get(base + "/getSamples", params=params, timeout=30)
    r.raise_for_status()
    usgs["getSamples"] = r.json()
except Exception as e:
    usgs["getSamples_error"] = str(e)

for arcsec in [1.0, 1/3]:
    try:
        # 0.004° square around the tower. Same geographic extent for both grids.
        w, s, e, n = lon - .002, lat - .002, lon + .002, lat + .002
        count = round(.004 * 3600 / arcsec)
        params = dict(bbox=f"{w},{s},{e},{n}", bboxSR=4326, imageSR=4326, size=f"{count},{count}",
                      format="tiff", pixelType="F32", interpolation="RSP_BilinearInterpolation", f="json")
        j = requests.get(base + "/exportImage", params=params, timeout=30).json()
        r = requests.get(j["href"], timeout=30)
        r.raise_for_status()
        a = np.asarray(Image.open(io.BytesIO(r.content)), dtype=float)
        ex = j["extent"]
        heights = []
        for la, lo in points[:3]:
            x = (lo - ex["xmin"]) / (ex["xmax"] - ex["xmin"]) * a.shape[1] - .5
            y = (ex["ymax"] - la) / (ex["ymax"] - ex["ymin"]) * a.shape[0] - .5
            x0, y0 = int(np.floor(x)), int(np.floor(y))
            dx, dy = x - x0, y - y0
            h = (a[y0,x0]*(1-dx) + a[y0,x0+1]*dx)*(1-dy) + (a[y0+1,x0]*(1-dx)+a[y0+1,x0+1]*dx)*dy
            heights.append(float(h))
        usgs[f"small_export_{arcsec:.3f}_arcsec"] = {"shape": list(a.shape), "extent": ex, "heights_m": heights}
    except Exception as exc:
        usgs[f"small_export_{arcsec:.3f}_arcsec"] = {"error": str(exc)}

try:
    usgs["existing_cached_1arcsec_heights_m"] = terrain.elevations_3dep([p[0] for p in points], [p[1] for p in points]).tolist()
except Exception as exc:
    usgs["cache_error"] = str(exc)

(OUT / "external-evidence.json").write_text(json.dumps({"pages": fetched, "usgs": usgs}, indent=2), encoding="utf-8")
print(json.dumps({"pages": fetched, "usgs": usgs}, indent=2))
