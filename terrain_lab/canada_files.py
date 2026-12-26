"""Heights inside Canada from its own bare-ground map, MRDEM (30 m), read from the file Canada publishes on Amazon S3.

The USGS files reach over the border too, but with much older data there: in the Rockies they are often 30 m off.
It is one large GeoTIFF in 512-pixel tiles, so a few small range requests get the ground around a station.
It is on a Lambert map grid, so heights are blended onto the worldwide 1 arc-second grid the USGS ones use.
"""

import json
import math
import struct
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .usgs_files import HEAD_BYTES, PX, TILE, _get, decode_tile

URL = "https://canelevation-dem.s3.ca-central-1.amazonaws.com/mrdem-30/mrdem-30-dtm.tif"
EXPECT = {258: 32, 259: 5, 277: 1, 317: 1, 322: TILE, 323: TILE, 339: 3}
BOX = (41.0, 84.0, -142.0, -52.0)       # south, north, west, east
OUTLINE_NORTH = 60.9                    # the outline stops at 61° north; past it, Canada is everything east of Alaska
_head, _lock = {}, threading.Lock()


# ------------------------------------------------------------------ which ground is Canada's
@lru_cache(maxsize=1)
def _outline():
    """Polygons (lon, lat) of Canada south of 61° north, from Natural Earth: good to about a kilometer."""
    return [np.array(p) for p in json.loads((Path(__file__).parent / "data" / "canada.json").read_text())]


@lru_cache(maxsize=256)
def mask(gx, gy, n):
    """Which of the n × n points from (gx, gy) of the worldwide 1″ grid are in Canada."""
    west, north = gx / PX - 180, 90 - gy / PX
    south, east = north - n / PX, west + n / PX
    if north < BOX[0] or south > BOX[1] or east < BOX[2] or west > BOX[3]:
        return np.zeros((n, n), bool)
    if south >= OUTLINE_NORTH:
        return np.broadcast_to((gx + np.arange(n) + .5) / PX - 180 >= -141, (n, n))
    img = Image.new("1", (n, n))
    draw = ImageDraw.Draw(img)
    for p in _outline():
        if p[:, 0].max() >= west and p[:, 0].min() <= east and p[:, 1].max() >= south and p[:, 1].min() <= north:
            draw.polygon(list(zip(((p[:, 0] - west) * PX - .5).tolist(), ((north - p[:, 1]) * PX - .5).tolist())), fill=1)
    return np.array(img)


# ------------------------------------------------------------------ the file
def _lambert(lat, lon):
    """East and north (m) on the Canada Atlas Lambert grid (EPSG:3979) for arrays of degrees."""
    a, f = 6378137.0, 1 / 298.257222101
    e = math.sqrt(f * (2 - f))
    m = lambda p: math.cos(p) / math.sqrt(1 - (e * math.sin(p)) ** 2)
    t = lambda p: np.tan(math.pi / 4 - p / 2) / ((1 - e * np.sin(p)) / (1 + e * np.sin(p))) ** (e / 2)
    p1, p2 = math.radians(49), math.radians(77)
    n = math.log(m(p1) / m(p2)) / math.log(t(p1) / t(p2))
    k = a * m(p1) / (n * t(p1) ** n)
    rho, theta = k * t(np.radians(lat)) ** n, n * np.radians(np.asarray(lon) + 95)
    return rho * np.sin(theta), k * t(p1) ** n - rho * np.cos(theta)


def parse_head(b):
    """Size, position and where the tile index sits, from the start of the (Big)TIFF."""
    if b[:8] != b"II+\0\x08\0\0\0":
        raise RuntimeError("not a little-endian BigTIFF")
    off, = struct.unpack_from("<Q", b, 8)
    count, = struct.unpack_from("<Q", b, off)
    tags = {}
    for i in range(count):
        tag, typ, n, val = struct.unpack_from("<HHQQ", b, off + 8 + 20 * i)
        tags[tag] = (typ, n, val & 0xFFFF if typ == 3 and n == 1 else val)
    for tag, want in EXPECT.items():
        if tags.get(tag, (0, 0, None))[2] != want:
            raise RuntimeError(f"unexpected TIFF layout (tag {tag})")
    if (tags[324][0], tags[325][0]) != (16, 4):
        raise RuntimeError("unexpected TIFF index")
    sx, sy = struct.unpack_from("<2d", b, tags[33550][2])
    px, py, _, west, north, _ = struct.unpack_from("<6d", b, tags[33922][2])
    if (px, py) != (0, 0) or sx != sy:
        raise RuntimeError("unexpected TIFF grid")
    return {"width": tags[256][2], "height": tags[257][2], "west": west, "north": north, "step": sx,
            "offsets": tags[324][2], "sizes": tags[325][2]}


def read(gx, gy, n, timeout):
    """n × n heights (meters, NaN where there is no data) from pixel (gx, gy) of the worldwide 1″ grid.

    timeout() gives the seconds a request may still take, and raises when time is up.
    """
    with _lock:
        h = _head.get(URL)
    if h is None:
        h = parse_head(_get(URL, 0, HEAD_BYTES - 1, timeout()))
        with _lock:
            _head[URL] = h
    lat = 90 - (gy + np.arange(n) + .5) / PX
    lon = (gx + np.arange(n) + .5) / PX - 180
    e, nn = _lambert(lat[:, None], lon[None])
    fx, fy = (e - h["west"]) / h["step"] - .5, (h["north"] - nn) / h["step"] - .5
    x0, y0 = math.floor(fx.min()), math.floor(fy.min())
    nx, ny = math.floor(fx.max()) + 2 - x0, math.floor(fy.max()) + 2 - y0
    z = np.full((ny, nx), np.nan, np.float32)
    across, down = math.ceil(h["width"] / TILE), math.ceil(h["height"] / TILE)
    cols = range(max(0, x0 // TILE), min(across - 1, (x0 + nx - 1) // TILE) + 1)
    rows = range(max(0, y0 // TILE), min(down - 1, (y0 + ny - 1) // TILE) + 1)
    if cols and rows:
        first, last = rows[0] * across + cols[0], rows[-1] * across + cols[-1]

        def index(at, code, size):
            return struct.unpack(f"<{last - first + 1}{code}",
                                 _get(URL, at + first * size, at + (last + 1) * size - 1, timeout()))

        def one(t):
            tx, ty = t
            i = ty * across + tx - first
            if not sizes[i]:
                return                      # a tile left out of the file: no data
            a = decode_tile(_get(URL, offsets[i], offsets[i] + sizes[i] - 1, timeout()), predictor=1)
            xa, xb = max(x0, tx * TILE), min(x0 + nx, (tx + 1) * TILE)
            ya, yb = max(y0, ty * TILE), min(y0 + ny, (ty + 1) * TILE)
            z[ya - y0:yb - y0, xa - x0:xb - x0] = a[ya - ty * TILE:yb - ty * TILE, xa - tx * TILE:xb - tx * TILE]

        with ThreadPoolExecutor(max_workers=6) as pool:
            o, s = pool.submit(index, h["offsets"], "Q", 8), pool.submit(index, h["sizes"], "I", 4)
            offsets, sizes = o.result(), s.result()
            list(pool.map(one, [(tx, ty) for ty in rows for tx in cols]))
    z[(z < -500) | (z > 9000)] = np.nan
    x, y = np.floor(fx).astype(int) - x0, np.floor(fy).astype(int) - y0
    a, b = (fx - x - x0).astype(np.float32), (fy - y - y0).astype(np.float32)
    top = z[y, x] * (1 - a) + z[y, x + 1] * a
    bottom = z[y + 1, x] * (1 - a) + z[y + 1, x + 1] * a
    return top * (1 - b) + bottom * b
