"""USGS 3DEP 1 arc-second heights, read from the files USGS publishes on Amazon S3.

These are the National Map's seamless 1″ GeoTIFFs, one per degree square. Each is
stored in 512-pixel tiles, so a few small range requests get the ground around a
station: no image has to be prepared for us, unlike the live elevation service.

Only what these files use is supported (float32, LZW, floating-point predictor); any
other layout raises, and the caller falls back to the live service.
"""

import io
import math
import struct
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import requests
from PIL import Image

from .places import HEADERS

URL = ("https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1/TIFF/current/"
       "{0}/USGS_1_{0}.tif")
PX = 3600            # pixels per degree
TILE = 512
HEAD_BYTES = 16384   # the TIFF directory and tile index sit at the start of the file
EXPECT = {258: 32, 259: 5, 277: 1, 317: 3, 322: TILE, 323: TILE, 339: 3}
_index = {}          # square name -> its index, or None where USGS has no file
_lock = threading.Lock()


class NoFile(RuntimeError):
    """USGS publishes no 1″ file for this square."""


def square(lat, lon):
    """USGS name of the 1° square holding a point: its north-west corner, e.g. n33w102."""
    n, w = math.ceil(lat), math.floor(lon)
    return f"{'n' if n >= 0 else 's'}{abs(n):02d}{'w' if w < 0 else 'e'}{abs(w):03d}"


def _get(url, first, last, timeout):
    r = requests.get(url, headers={**HEADERS, "Range": f"bytes={first}-{last}"}, timeout=timeout)
    if r.status_code in (403, 404):
        raise NoFile(url)
    r.raise_for_status()
    if r.status_code != 206:
        raise RuntimeError(f"HTTP {r.status_code} to a range request")
    return r.content


def parse_index(b):
    """What reading tiles needs from the start of the file: size, position and tile offsets."""
    if b[:4] != b"II*\0":
        raise RuntimeError("not a little-endian TIFF")
    off, = struct.unpack_from("<I", b, 4)
    count, = struct.unpack_from("<H", b, off)
    tags = {}
    for i in range(count):
        tag, typ, n, val = struct.unpack_from("<HHII", b, off + 2 + 12 * i)
        tags[tag] = (n, val & 0xFFFF if typ == 3 and n == 1 else val)
    for tag, want in EXPECT.items():
        if tags.get(tag, (0, None))[1] != want:
            raise RuntimeError(f"unexpected TIFF layout (tag {tag})")
    n, at = tags[324]
    offsets = struct.unpack_from(f"<{n}I", b, at)
    sizes = struct.unpack_from(f"<{n}I", b, tags[325][1])
    sx, sy = struct.unpack_from("<2d", b, tags[33550][1])
    px, py, _, west, north, _ = struct.unpack_from("<6d", b, tags[33922][1])
    x0, y0 = (west + 180) * PX, (90 - north) * PX          # file corner on the worldwide 1″ grid
    if (px, py) != (0, 0) or max(abs(s * PX - 1) for s in (sx, sy)) > 1e-6 or \
            max(abs(v - round(v)) for v in (x0, y0)) > 0.01:
        raise RuntimeError("unexpected TIFF grid")
    return {"width": tags[256][1], "height": tags[257][1], "x0": round(x0), "y0": round(y0),
            "offsets": offsets, "sizes": sizes}


def decode_tile(data, predictor=3):
    """Heights in one compressed tile, decoded by wrapping it as a one-tile TIFF for Pillow."""
    tags = [(256, 4, TILE), (257, 4, TILE), (258, 3, 32), (259, 3, 5), (262, 3, 1), (277, 3, 1), (284, 3, 1),
            (317, 3, predictor), (322, 3, TILE), (323, 3, TILE), (324, 4, 0), (325, 4, len(data)), (339, 3, 3)]
    start = 8 + 2 + 12 * len(tags) + 4
    head = b"II*\0" + struct.pack("<IH", 8, len(tags)) + b"".join(
        struct.pack("<HHII", t, typ, 1, start if t == 324 else v) for t, typ, v in tags) + b"\0" * 4
    a = np.asarray(Image.open(io.BytesIO(head + data)), dtype=np.float32)
    if a.shape != (TILE, TILE):
        raise RuntimeError(f"unexpected tile size {a.shape}")
    return a


def read(gx, gy, n, timeout):
    """n × n heights (meters, NaN where there is no data) from pixel (gx, gy) of the worldwide 1″ grid.

    The square is chosen by the middle of the block; blocks used here never cross a degree line.
    timeout() gives the seconds a request may still take, and raises when time is up.
    """
    name = square(90 - (gy + n / 2) / PX, (gx + n / 2) / PX - 180)
    url = URL.format(name)
    with _lock:
        known, idx = name in _index, _index.get(name)
    if not known:
        try:
            idx = parse_index(_get(url, 0, HEAD_BYTES - 1, timeout()))
        except NoFile:
            idx = None
        with _lock:
            _index[name] = idx
    if idx is None:
        raise NoFile(name)
    x, y = gx - idx["x0"], gy - idx["y0"]
    if x < 0 or y < 0 or x + n > idx["width"] or y + n > idx["height"]:
        raise RuntimeError(f"block is outside {name}")
    across = math.ceil(idx["width"] / TILE)
    out = np.full((n, n), np.nan, dtype=np.float32)

    def one(t):
        tx, ty = t
        i = ty * across + tx
        if not idx["sizes"][i]:
            return                      # a tile left out of the file: no data
        data = _get(url, idx["offsets"][i], idx["offsets"][i] + idx["sizes"][i] - 1, timeout())
        a = decode_tile(data)
        xa, xb = max(x, tx * TILE), min(x + n, (tx + 1) * TILE)
        ya, yb = max(y, ty * TILE), min(y + n, (ty + 1) * TILE)
        out[ya - y:yb - y, xa - x:xb - x] = a[ya - ty * TILE:yb - ty * TILE, xa - tx * TILE:xb - tx * TILE]

    wanted = [(tx, ty) for ty in range(y // TILE, (y + n - 1) // TILE + 1)
              for tx in range(x // TILE, (x + n - 1) // TILE + 1)]
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(one, wanted))
    out[(out < -500) | (out > 9000)] = np.nan
    return out
