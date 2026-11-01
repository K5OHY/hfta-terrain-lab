"""Terrain profiles.

In the US: USGS 3DEP 1 arc-second (~30 m) elevation from the National Map
ImageServer, fetched in 0.2° blocks and cached on disk.
Elsewhere, or if 3DEP fails: AWS Terrain Tiles (Terrarium PNG encoding), free
and worldwide: https://registry.opendata.aws/terrain-tiles/
"""

import io
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import requests
from PIL import Image

TILE_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
ZOOM = 14  # ~9.5 m per pixel at the equator, finer toward the poles
CACHE_DIR = Path.home() / ".cache" / "hfta-web" / "tiles"
EARTH_R = 6371008.8

DEP_URL = ("https://elevation.nationalmap.gov/arcgis/rest/services/"
           "3DEPElevation/ImageServer/exportImage")
DEP_CACHE = Path.home() / ".cache" / "hfta-web" / "3dep"
DEP_PX = 3600   # pixels per degree: 1 arc-second
DEP_N = 720     # pixels per block side: 0.2°
SOURCE_3DEP = "USGS 3DEP 1″"
SOURCE_AWS = "AWS Terrain Tiles"
_dep_locks = {}
_dep_lock = threading.Lock()


# ------------------------------------------------------------------ AWS Terrain Tiles
@lru_cache(maxsize=256)
def _tile(z, x, y):
    path = CACHE_DIR / f"{z}_{x}_{y}.png"
    if path.exists():
        data = path.read_bytes()
    else:
        r = requests.get(TILE_URL.format(z=z, x=x, y=y), timeout=30)
        r.raise_for_status()
        data = r.content
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    rgb = np.asarray(Image.open(io.BytesIO(data)).convert("RGB"), dtype=float)
    return rgb[..., 0] * 256 + rgb[..., 1] + rgb[..., 2] / 256 - 32768


def elevation(lat, lon, z=ZOOM):
    """Ground elevation in meters from AWS Terrain Tiles, bilinear between pixels."""
    n = 2 ** z
    fx = (lon + 180) / 360 * n * 256
    lat_r = math.radians(lat)
    fy = (1 - math.asinh(math.tan(lat_r)) / math.pi) / 2 * n * 256
    fx, fy = fx - 0.5, fy - 0.5  # pixel centers
    x0, y0 = math.floor(fx), math.floor(fy)
    dx, dy = fx - x0, fy - y0

    def px(x, y):
        tile = _tile(z, (x // 256) % n, y // 256)
        return tile[y % 256, x % 256]

    top = px(x0, y0) * (1 - dx) + px(x0 + 1, y0) * dx
    bot = px(x0, y0 + 1) * (1 - dx) + px(x0 + 1, y0 + 1) * dx
    return top * (1 - dy) + bot * dy


# ------------------------------------------------------------------ USGS 3DEP
def in_us(lat, lon):
    """Rough box around the US states and territories 3DEP covers."""
    return (24 <= lat <= 50 and -125.5 <= lon <= -66) or \
           (51 <= lat <= 72 and -180 <= lon <= -129) or \
           (18.5 <= lat <= 22.5 and -161 <= lon <= -154) or \
           (17.5 <= lat <= 18.7 and -68 <= lon <= -64.5)


def _block_bbox(tx, ty):
    w = tx * DEP_N / DEP_PX - 180
    n = 90 - ty * DEP_N / DEP_PX
    return w, n - DEP_N / DEP_PX, w + DEP_N / DEP_PX, n


@lru_cache(maxsize=64)
def _dep_block(tx, ty):
    """One 0.2° block of 3DEP heights (meters, NaN where there is no data)."""
    path = DEP_CACHE / f"{tx}_{ty}.npy"
    if path.exists():
        return np.load(path)
    with _dep_lock:
        lock = _dep_locks.setdefault((tx, ty), threading.Lock())
    with lock:
        if path.exists():
            return np.load(path)
        w, s, e, n = _block_bbox(tx, ty)
        params = dict(bbox=f"{w:.6f},{s:.6f},{e:.6f},{n:.6f}", bboxSR=4326, imageSR=4326,
                      size=f"{DEP_N},{DEP_N}", format="tiff", pixelType="F32",
                      interpolation="RSP_BilinearInterpolation", f="json")
        err = None
        for attempt in range(5):
            try:
                j = requests.get(DEP_URL, params=params, timeout=60).json()
                if "href" not in j:
                    raise RuntimeError(j.get("error", {}).get("message", "no image"))
                r = requests.get(j["href"], timeout=60)
                r.raise_for_status()
                a = np.asarray(Image.open(io.BytesIO(r.content)), dtype=np.float32)
                if a.shape != (DEP_N, DEP_N):
                    raise RuntimeError(f"unexpected block size {a.shape}")
                a = np.where((a < -500) | (a > 9000), np.nan, a).astype(np.float32)
                path.parent.mkdir(parents=True, exist_ok=True)
                np.save(path, a)
                return a
            except Exception as e:  # network hiccup or a busy server: try again
                err = e
                time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"3DEP: {err}")


def _dep_blocks_for(lats, lons):
    fx = (np.asarray(lons) + 180) * DEP_PX - 0.5
    fy = (90 - np.asarray(lats)) * DEP_PX - 0.5
    xs = np.floor(fx).astype(int)
    ys = np.floor(fy).astype(int)
    need = set()
    for dx in (0, 1):
        for dy in (0, 1):
            need.update(zip(((xs + dx) // DEP_N).tolist(), ((ys + dy) // DEP_N).tolist()))
    return fx, fy, need


def _prefetch(blocks):
    blocks = [b for b in blocks if not (DEP_CACHE / f"{b[0]}_{b[1]}.npy").exists()]
    if blocks:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda b: _dep_block(*b), blocks))


def elevations_3dep(lats, lons):
    """3DEP heights (m) at many points, bilinear between 1″ pixel centers."""
    fx, fy, need = _dep_blocks_for(lats, lons)
    _prefetch(need)
    x0, y0 = np.floor(fx).astype(int), np.floor(fy).astype(int)
    ax, ay = fx - x0, fy - y0

    def px(x, y):
        out = np.empty(len(x), dtype=float)
        for i, (xx, yy) in enumerate(zip(x, y)):
            out[i] = _dep_block(int(xx // DEP_N), int(yy // DEP_N))[yy % DEP_N, xx % DEP_N]
        return out

    top = px(x0, y0) * (1 - ax) + px(x0 + 1, y0) * ax
    bot = px(x0, y0 + 1) * (1 - ax) + px(x0 + 1, y0 + 1) * ax
    return top * (1 - ay) + bot * ay


def prefetch_area(lat, lon, radius_m):
    """Fetch every 3DEP block within radius_m of a point (for an all-around sweep)."""
    if not in_us(lat, lon):
        return
    dlat = radius_m / 111_320 + 0.002
    dlon = dlat / max(0.1, math.cos(math.radians(lat)))
    lats = np.array([lat - dlat, lat - dlat, lat + dlat, lat + dlat, lat])
    lons = np.array([lon - dlon, lon + dlon, lon - dlon, lon + dlon, lon])
    _, _, need = _dep_blocks_for(lats, lons)
    xs = [b[0] for b in need]
    ys = [b[1] for b in need]
    try:
        _prefetch([(x, y) for x in range(min(xs), max(xs) + 1) for y in range(min(ys), max(ys) + 1)])
    except Exception:
        pass  # profile() falls back to AWS tiles per heading


# ------------------------------------------------------------------ profiles
def destination(lat, lon, bearing_deg, dist_m):
    """Great-circle point dist_m from (lat, lon) along bearing_deg."""
    p1, l1, b = map(math.radians, (lat, lon, bearing_deg))
    d = dist_m / EARTH_R
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1),
                         math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540) % 360 - 180


def profile_with_source(lat, lon, bearing_deg, length_m=4410, step_m=30, source="auto"):
    """(distances m, heights m, source name) along a bearing, starting at the tower."""
    dist = np.arange(0, length_m + step_m / 2, step_m, dtype=float)
    pts = [destination(lat, lon, bearing_deg, d) for d in dist]
    if source in ("auto", "3dep") and in_us(lat, lon):
        try:
            hgt = elevations_3dep([p[0] for p in pts], [p[1] for p in pts])
            if np.isfinite(hgt).all():
                return dist, hgt, SOURCE_3DEP
        except Exception:
            pass
    hgt = np.array([elevation(*p) for p in pts])
    return dist, hgt, SOURCE_AWS


def profile(lat, lon, bearing_deg, length_m=4410, step_m=30):
    """Distances and heights in meters along a bearing, starting at the tower."""
    d, h, _ = profile_with_source(lat, lon, bearing_deg, length_m, step_m)
    return d, h


def parse_pro(text):
    """Parse an HFTA .PRO file. Returns (dist_m, height_m)."""
    lines = [l.strip() for l in text.splitlines() if l.strip() and not l.lstrip().startswith(("#", ";"))]
    if not lines:
        raise ValueError("The profile file is empty.")
    header = lines[0].lower()
    has_header = header.startswith(("feet", "foot", "meters", "metres"))
    factor = 1 / 3.28084 if header.startswith(("feet", "foot")) else 1.0
    rows = []
    for line in lines[1:] if has_header else lines:
        parts = line.split()
        try:
            rows.append((float(parts[0]) * factor, float(parts[1]) * factor))
        except (ValueError, IndexError):
            raise ValueError("Each profile row must contain distance and elevation numbers.")
    arr = np.array(rows, dtype=float)
    if len(arr) < 3 or not np.isfinite(arr).all():
        raise ValueError("Use at least three finite distance/elevation pairs.")
    if abs(arr[0, 0]) > 0.01 or not np.all(np.diff(arr[:, 0]) > 0):
        raise ValueError("Profile distances must start at zero and increase on every row.")
    if arr[-1, 0] > 20000:
        raise ValueError("Profile distance must be no more than 20 km.")
    # The Fortran core would otherwise silently truncate long uploaded profiles.
    if len(arr) > 148:
        d = np.linspace(0, arr[-1, 0], 148)
        return d, np.interp(d, arr[:, 0], arr[:, 1])
    return arr[:, 0], arr[:, 1]


def to_pro(dist_m, height_m):
    return "meters\n" + "".join(f"{d:12.1f} {h:8.1f}\n" for d, h in zip(dist_m, height_m))
