"""Heights for a whole area, from the best source that covers it.

National bare-ground maps come first, then a worldwide estimate of the bare ground. Copernicus, which counts
treetops and roofs as ground, is only used where nothing else has data, and its results carry a warning.

Every source is read over the network with range requests, so only the ground around the area is downloaded.
Heights land on one worldwide 1 arc-second grid, whose points sit where the USGS ones do (half an arc-second off
the whole ones) so that those are used exactly as published. They are kept on disk in 0.25° blocks. Needs rasterio.
"""

import json
import math
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import requests

from .places import HEADERS

PX = 3600                       # points per degree
BLOCK = 900                     # points per side of a cached block: 0.25°
CACHE = Path(os.environ.get("HFTA_AREA_CACHE", Path.home() / ".cache" / "hf-terrain-lab" / "ground"))
GDAL = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="4", GDAL_HTTP_RETRY_DELAY="1",
            GDAL_HTTP_TIMEOUT="60", GDAL_HTTP_CONNECTTIMEOUT="15", VSI_CACHE="TRUE", GDAL_HTTP_USERAGENT=HEADERS["User-Agent"])

USGS = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1/TIFF/current/{0}/USGS_1_{0}.tif"
MRDEM = "https://canelevation-dem.s3.ca-central-1.amazonaws.com/mrdem-30/mrdem-30-dtm.tif"
IGN = "https://data.geopf.fr/wms-r/wms"
GEDTM = "https://s3.opengeohub.org/global/dtm/v1.2/gedtm_rf_m_30m_s_20060101_20151231_go_epsg.4326.3855_v1.2.tif"
COP = "https://copernicus-dem-{0}m.s3.amazonaws.com/{1}/{1}.tif"
COVER = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{0}_Map.tif"

# kind: "bare" is measured bare ground, "estimate" is bare ground worked out by a model, "surface" includes trees and roofs
SOURCES = {
    # Canada first, but only inside Canada: the USGS files reach over the border with much older data (in the Rockies they are
    # often 30 m off), while the Canadian one reaches into the US without the airborne surveys USGS has there.
    "mrdem": {"name": "Canada MRDEM", "kind": "bare",
              "credit": "Contains information licensed under the Open Government Licence – Canada"},
    "usgs": {"name": "USGS 3DEP", "kind": "bare", "credit": "Elevation: USGS 3D Elevation Program"},
    "ign": {"name": "France IGN RGE ALTI", "kind": "bare", "credit": "Elevation: IGN RGE ALTI, Licence Ouverte 2.0"},
    "gedtm": {"name": "GEDTM30 (world estimate)", "kind": "estimate", "credit": "Elevation: GEDTM30, OpenGeoHub, CC BY 4.0"},
    "cop30": {"name": "Copernicus 30 m", "kind": "surface",
              "credit": "Produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, "
                        "provided under COPERNICUS by the European Union and ESA; all rights reserved"},
    "cop90": {"name": "Copernicus 90 m", "kind": "surface",
              "credit": "Produced using Copernicus WorldDEM-90 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, "
                        "provided under COPERNICUS by the European Union and ESA; all rights reserved"},
}
ORDER = list(SOURCES)
SEA = len(ORDER)                # source number for open water with no data
NONE = 255


class NotReached(RuntimeError):
    """A source that should cover the area could not be read."""


# ------------------------------------------------------------------ reading one block from one source
def _bounds(bx, by):
    """West, south, east, north edges of the block; its points are half an arc-second inside them."""
    w, n = bx * BLOCK / PX - 180, 90 - by * BLOCK / PX
    return w, n - BLOCK / PX, w + BLOCK / PX, n


def _open(url):
    import rasterio
    return rasterio.open("/vsicurl/" + url)


def _blend(z, fy, fx):
    """Bilinear heights at every row fy and column fx (counted from the first cell's middle). NaN next to missing cells."""
    y, x = np.floor(fy).astype(int), np.floor(fx).astype(int)
    b, a = (fy - y).astype(np.float32)[:, None], (fx - x).astype(np.float32)[None]
    # a place exactly on a row or column doesn't need the next one, which may be missing
    y1, x1 = np.where(b[:, 0] < 1e-3, y, y + 1), np.where(a[0] < 1e-3, x, x + 1)
    up, down = z[y][:, x] * (1 - a) + z[y][:, x1] * a, z[y1][:, x] * (1 - a) + z[y1][:, x1] * a
    return up * (1 - b) + down * b


def _degrees(url, bx, by, nodata=None, edge=False):
    """The block read from a GeoTIFF in degrees, NaN where the file has nothing.

    edge: the tiles meet without overlapping, so a point between two of them takes the nearest height in this one."""
    import rasterio
    from rasterio.windows import Window
    w, s, e, n = _bounds(bx, by)
    mid = (np.arange(BLOCK) + .5) / PX
    with rasterio.Env(**GDAL), _open(url) as d:
        t, bad = d.transform, d.nodata if d.nodata is not None else nodata
        fx, fy = (w + mid - t.c) / t.a - .5, (n - mid - t.f) / t.e - .5
        fx, fy = np.round(fx, 4), np.round(fy, 4)          # the same points to within rounding: use them as they are
        if edge:
            fx, fy = np.clip(fx, 0, d.width - 1), np.clip(fy, 0, d.height - 1)
        x0, y0 = math.floor(fx[0]), math.floor(fy[0])
        nx, ny = math.floor(fx[-1]) + 2 - x0, math.floor(fy[-1]) + 2 - y0
        a, b, g, h = max(x0, 0), min(x0 + nx, d.width), max(y0, 0), min(y0 + ny, d.height)
        z = np.full((ny, nx), np.nan, np.float32)
        if a < b and g < h:
            v = d.read(1, window=Window(a, g, b - a, h - g)).astype(np.float32)
            if bad is not None:
                v[np.isclose(v, bad)] = np.nan
            v[~((v > -500) & (v < 9000))] = np.nan
            z[g - y0:h - y0, a - x0:b - x0] = v
    return _blend(z, fy - y0, fx - x0)


def _warp(url, bx, by):
    """The block read from a GeoTIFF in another map projection."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_bounds
    from rasterio.vrt import WarpedVRT
    with rasterio.Env(**GDAL), _open(url) as d:
        with WarpedVRT(d, crs="EPSG:4326", transform=from_bounds(*_bounds(bx, by), BLOCK, BLOCK), width=BLOCK, height=BLOCK,
                       resampling=Resampling.bilinear) as v:
            return v.read(1, masked=True).astype(np.float32).filled(np.nan)


def _there(url):
    """True if the file exists, False if the server says it doesn't."""
    r = requests.head(url, headers=HEADERS, timeout=20)
    if r.status_code in (403, 404):
        return False
    r.raise_for_status()
    return True


def _corner(bx, by, step=1):
    """South-west corner of the step-degree square that holds the block."""
    w, s, e, n = _bounds(bx, by)
    return math.floor((s + n) / 2 / step) * step, math.floor((w + e) / 2 / step) * step


def _usgs(bx, by):
    la, lo = _corner(bx, by)
    if not (la >= 17 and -180 <= lo <= -64 or la in (13, 14, 15) and 144 <= lo <= 146 or la == -15 and lo in (-171, -170)):
        return None
    n = la + 1
    u = USGS.format(f"{'n' if n >= 0 else 's'}{abs(n):02d}{'w' if lo < 0 else 'e'}{abs(lo):03d}")
    return _degrees(u, bx, by, -999999) if _there(u) else None


@lru_cache(maxsize=1)
def _canada():
    """Outline of Canada south of 61° north, from Natural Earth: exact to about a kilometer along the US border."""
    return json.loads((Path(__file__).parent / "data" / "canada.json").read_text())


def in_canada(bx, by):
    """Which points of the block are in Canada."""
    from rasterio.features import rasterize
    from rasterio.transform import from_bounds
    if _bounds(bx, by)[1] >= 60.9:
        return np.full((BLOCK, BLOCK), _bounds(bx, by)[0] >= -141)
    return rasterize([{"type": "Polygon", "coordinates": [p]} for p in _canada()], (BLOCK, BLOCK),
                     transform=from_bounds(*_bounds(bx, by), BLOCK, BLOCK)).astype(bool)


def _mrdem(bx, by):
    la, lo = _corner(bx, by)
    if not (la >= 41 and -142 <= lo <= -52):
        return None
    m = in_canada(bx, by)
    if not m.any():
        return None
    z = _warp(MRDEM, bx, by)
    z[~m] = np.nan
    return z


def _ign(bx, by):
    w, s, e, n = _bounds(bx, by)
    if e < -5.3 or w > 9.9 or n < 41.2 or s > 51.2:
        return None
    r = requests.get(IGN, headers=HEADERS, timeout=60, params={
        "SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap", "LAYERS": "ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES", "STYLES": "",
        "CRS": "EPSG:4326", "BBOX": f"{s},{w},{n},{e}", "WIDTH": BLOCK, "HEIGHT": BLOCK, "FORMAT": "image/x-bil;bits=32"})
    r.raise_for_status()
    if len(r.content) != BLOCK * BLOCK * 4:
        raise RuntimeError("unexpected answer from IGN")
    z = np.frombuffer(r.content, "<f4").reshape(BLOCK, BLOCK).copy()
    m = np.pad(z < -500, 2)                                # at the border IGN blends "no data" into the heights beside it
    near = np.any([np.roll(m, (i, j), (0, 1)) for i in range(-2, 3) for j in range(-2, 3)], axis=0)[2:-2, 2:-2]
    z[near] = np.nan
    return z


def _gedtm(bx, by):
    return _degrees(GEDTM, bx, by)


def _cop(bx, by, res):
    la, lo = _corner(bx, by)
    t = f"Copernicus_DSM_COG_{10 if res == 30 else 30}_{'S' if la < 0 else 'N'}{abs(la):02d}_00_{'W' if lo < 0 else 'E'}{abs(lo):03d}_00_DEM"
    u = COP.format(res, t)
    return _degrees(u, bx, by, edge=True) if _there(u) else None


READ = {"usgs": _usgs, "mrdem": _mrdem, "ign": _ign, "gedtm": _gedtm,
        "cop30": lambda x, y: _cop(x, y, 30), "cop90": lambda x, y: _cop(x, y, 90)}


# ------------------------------------------------------------------ blocks on disk
_locks, _lock = {}, threading.Lock()


def _keep(path, **arrays):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.stem}.{os.getpid()}.{threading.get_ident()}.npz")
    np.savez_compressed(tmp, **arrays)
    os.replace(tmp, path)


def _load(path):
    try:
        with np.load(path) as z:
            return {k: z[k] for k in z}
    except (OSError, ValueError, KeyError):
        return None                                        # missing or damaged: fetch it again


def _part(source, bx, by):
    """One source's heights for a block, or None where it has nothing."""
    f = CACHE / source / f"{bx}_{by}.npz"
    with _lock:
        guard = _locks.setdefault(f, threading.Lock())
    with guard:
        old = _load(f)
        if old is not None:
            return old["z"] if old["z"].size else None
        a = READ[source](bx, by)
        if a is not None:
            a = a.astype(np.float32)
            a[~((a > -500) & (a < 9000))] = np.nan         # also catches each source's own "no data" value
            if np.isnan(a).all():
                a = None
        _keep(f, z=np.zeros(0, np.float32) if a is None else a)
        return a


def block(bx, by, order=None):
    """Heights and source number for every point of a block, plus the sources that couldn't be reached."""
    z, src, failed = np.full((BLOCK, BLOCK), np.nan, np.float32), np.full((BLOCK, BLOCK), NONE, np.uint8), {}
    for s in order or ORDER:
        try:
            a = _part(s, bx, by)
        except Exception as e:                             # one source being down must not stop the others
            failed[s] = str(e)[:200]
            continue
        if a is not None:
            m = np.isnan(z) & ~np.isnan(a)
            z[m], src[m] = a[m], ORDER.index(s)
        if not np.isnan(z).any():
            break
    m = np.isnan(z)
    if m.any() and "cop30" not in failed and "cop90" not in failed:
        z[m], src[m] = 0, SEA                              # Copernicus leaves only open sea out
    return z, src, failed


def _classes(url, bx, by):
    """The commonest land cover class in every cell."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.windows import from_bounds
    with rasterio.Env(**GDAL), _open(url) as d:
        return d.read(1, window=from_bounds(*_bounds(bx, by), d.transform), out_shape=(BLOCK, BLOCK), resampling=Resampling.mode)


def cover(bx, by):
    """ESA WorldCover land cover for a block: 10 trees, 50 buildings, 80 water, 95 mangroves, 0 unknown."""
    f = CACHE / "cover" / f"{bx}_{by}.npz"
    old = _load(f)
    if old is not None:
        return old["c"]
    la, lo = _corner(bx, by, 3)
    u = COVER.format(f"{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}")
    c = _classes(u, bx, by) if _there(u) else np.full((BLOCK, BLOCK), 80, np.uint8)
    _keep(f, c=c)
    return c


# ------------------------------------------------------------------ an area
class Ground:
    """Heights (z), source numbers (src) and land cover for a box plus pad meters on every side."""

    def __init__(self, w, s, e, n, pad=4600, order=None, progress=None):
        dy = pad / 111320
        dx = dy / math.cos(math.radians(max(abs(s), abs(n))))
        self.x0, self.y0 = math.floor((w - dx + 180) * PX), math.floor((90 - n - dy) * PX)      # first point, east and south from the corner
        nx, ny = math.ceil((e + dx + 180) * PX) - self.x0 + 1, math.ceil((90 - s + dy) * PX) - self.y0 + 1
        self.z, self.src = np.zeros((ny, nx), np.float32), np.zeros((ny, nx), np.uint8)
        self.cover, self.failed = np.zeros((ny, nx), np.uint8), {}
        self.cover_ok = True
        jobs = [(bx, by) for by in range(self.y0 // BLOCK, (self.y0 + ny - 1) // BLOCK + 1)
                for bx in range(self.x0 // BLOCK, (self.x0 + nx - 1) // BLOCK + 1)]

        def one(j):
            z, src, failed = block(*j, order)
            try:
                c = cover(*j)
            except Exception:
                c = None
            return j, z, src, failed, c

        with ThreadPoolExecutor(4) as pool:
            for k, ((bx, by), z, src, failed, c) in enumerate(pool.map(one, jobs)):
                self.failed.update(failed)
                a, b = max(self.y0, by * BLOCK), min(self.y0 + ny, (by + 1) * BLOCK)
                g, h = max(self.x0, bx * BLOCK), min(self.x0 + nx, (bx + 1) * BLOCK)
                to = np.s_[a - self.y0:b - self.y0, g - self.x0:h - self.x0]
                at = np.s_[a - by * BLOCK:b - by * BLOCK, g - bx * BLOCK:h - bx * BLOCK]
                self.z[to], self.src[to] = z[at], src[at]
                if c is None:
                    self.cover_ok = False
                else:
                    self.cover[to] = c[at]
                if progress:
                    progress(k + 1, len(jobs))
        if np.isnan(self.z).any():
            raise NotReached("The elevation service couldn't be reached. " + "; ".join(f"{SOURCES[k]['name']}: {v}" for k, v in self.failed.items()))

    def index(self, lat, lon):
        """Nearest grid row and column for arrays of places."""
        r = np.floor((90 - np.asarray(lat)) * PX - self.y0).astype(int)
        c = np.floor((np.asarray(lon) + 180) * PX - self.x0).astype(int)
        return np.clip(r, 0, self.z.shape[0] - 1), np.clip(c, 0, self.z.shape[1] - 1)

    def share(self, codes, lat, lon, radius_m):
        """Part of the ground within about radius_m (a square) that has one of these land cover codes, 0..1."""
        q = np.pad(np.isin(self.cover, codes).astype(np.int64).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        r, c = self.index(lat, lon)
        ky = max(0, round(radius_m / 30.9))
        kx = np.maximum(0, np.rint(radius_m / (30.9 * np.cos(np.radians(lat))))).astype(int)
        a, b = np.maximum(r - ky, 0), np.minimum(r + ky + 1, self.z.shape[0])
        g, h = np.maximum(c - kx, 0), np.minimum(c + kx + 1, self.z.shape[1])
        return (q[b, h] - q[a, h] - q[b, g] + q[a, g]) / ((b - a) * (h - g))


def heights(z, x0, y0, lat, lon):
    """Bilinear heights from a grid cut out of the worldwide one."""
    fx, fy = (lon + 180) * PX - x0 - .5, (90 - lat) * PX - y0 - .5
    x = np.clip(np.floor(fx).astype(int), 0, z.shape[1] - 2)
    y = np.clip(np.floor(fy).astype(int), 0, z.shape[0] - 2)
    a, b = np.clip(fx - x, 0, 1), np.clip(fy - y, 0, 1)
    return (z[y, x] * (1 - a) + z[y, x + 1] * a) * (1 - b) + (z[y + 1, x] * (1 - a) + z[y + 1, x + 1] * a) * b
