"""Terrain profiles, with a record of where every height came from.

In the US: USGS 3DEP elevation on a 1 arc-second grid, in 0.2° blocks cached on
disk. Blocks come from the files USGS publishes on Amazon S3 (usgs_files.py), or
from the National Map's live elevation service where there is no file.
In Canada: its own bare-ground map, MRDEM (canada_files.py), on the same grid. The USGS
files reach over the border, but with much older data there.
Elsewhere, or if both fail or run out of time: AWS Terrain Tiles (Terrarium
PNG encoding), free and worldwide: https://registry.opendata.aws/terrain-tiles/

Network work is bounded: a profile gets one overall deadline (default 12 s)
for these, after which it falls back to AWS and says why. Cache files are written
atomically and checked when read.
"""

import io
import json
import math
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np
import requests
from PIL import Image

TILE_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
ZOOM = 14  # ~9.5 m per pixel at the equator, finer toward the poles
CACHE_DIR = Path.home() / ".cache" / "hfta-web" / "tiles"
EARTH_R = 6371008.8

from . import canada_files, usgs_files  # noqa: E402
from .places import HEADERS  # noqa: E402  (same User-Agent for every outside service)

DEP_URL = ("https://elevation.nationalmap.gov/arcgis/rest/services/"
           "3DEPElevation/ImageServer/exportImage")
DEP_CACHE = Path.home() / ".cache" / "hfta-web" / "3dep"
DEP_PX = 3600   # pixels per degree: 1 arc-second
DEP_N = 720     # pixels per block side: 0.2°
DEP_INTERP = "RSP_BilinearInterpolation"
CACHE_VERSION = 1
SOURCE_3DEP = "USGS 3DEP 1″"
SOURCE_CANADA = "Canada MRDEM 30 m"
SOURCE_AWS = "AWS Terrain Tiles"
DEADLINE_S = 12.0          # total time a profile may spend waiting on USGS before falling back
BREAKER_S = 120.0          # after a USGS timeout, skip it for this long (keeps sweeps bounded)
_dep_locks = {}
_dep_lock = threading.Lock()
_dep_down_until = 0.0
_dep_down_reason = ""
_canada_down_until = 0.0    # the same, for Canada's map
_canada_down_reason = ""


class DeadlineExceeded(TimeoutError):
    pass


def _remaining(deadline):
    return math.inf if deadline is None else deadline - time.monotonic()


def _atomic_write(path, data: bytes):
    """Write via a temporary file and rename, so a crash never leaves a half-written cache file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _utc(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


# ------------------------------------------------------------------ AWS Terrain Tiles
def _decode_tile(data):
    img = Image.open(io.BytesIO(data)).convert("RGB")
    if img.size != (256, 256):
        raise ValueError(f"unexpected tile size {img.size}")
    rgb = np.asarray(img, dtype=float)
    return rgb[..., 0] * 256 + rgb[..., 1] + rgb[..., 2] / 256 - 32768


@lru_cache(maxsize=256)
def _tile(z, x, y):
    path = CACHE_DIR / f"{z}_{x}_{y}.png"
    if path.exists():
        try:
            return _decode_tile(path.read_bytes())
        except Exception:
            path.unlink(missing_ok=True)       # damaged cache file: fetch it again
    r = requests.get(TILE_URL.format(z=z, x=x, y=y), headers=HEADERS, timeout=15)
    r.raise_for_status()
    arr = _decode_tile(r.content)            # validate before caching
    _atomic_write(path, r.content)
    return arr


def _tile_xy(lat, lon, z=ZOOM):
    n = 2 ** z
    fx = (lon + 180) / 360 * n * 256 - 0.5
    fy = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n * 256 - 0.5
    return fx, fy, n


def elevation(lat, lon, z=ZOOM):
    """Ground elevation in meters from AWS Terrain Tiles, bilinear between pixels."""
    fx, fy, n = _tile_xy(lat, lon, z)
    x0, y0 = math.floor(fx), math.floor(fy)
    dx, dy = fx - x0, fy - y0

    def px(x, y):
        tile = _tile(z, (x // 256) % n, y // 256)
        return tile[y % 256, x % 256]

    top = px(x0, y0) * (1 - dx) + px(x0 + 1, y0) * dx
    bot = px(x0, y0 + 1) * (1 - dx) + px(x0 + 1, y0 + 1) * dx
    return top * (1 - dy) + bot * dy


def _aws_tiles_used(pts, z=ZOOM):
    used = set()
    for lat, lon in pts:
        fx, fy, n = _tile_xy(lat, lon, z)
        for dx in (0, 1):
            for dy in (0, 1):
                used.add((int(math.floor(fx) + dx) // 256 % n, int(math.floor(fy) + dy) // 256))
    return sorted(used)


# ------------------------------------------------------------------ USGS 3DEP
def in_us(lat, lon):
    """Rough box around the US states and territories 3DEP covers."""
    return (24 <= lat <= 50 and -125.5 <= lon <= -66) or \
           (51 <= lat <= 72 and -180 <= lon <= -129) or \
           (18.5 <= lat <= 22.5 and -161 <= lon <= -154) or \
           (17.5 <= lat <= 18.7 and -68 <= lon <= -64.5)


def in_canada(lats, lons):
    """Which of these places are in Canada (its outline is good to about a kilometer)."""
    x = np.floor((np.atleast_1d(lons) + 180.0) * DEP_PX).astype(int)
    y = np.floor((90.0 - np.atleast_1d(lats)) * DEP_PX).astype(int)
    out = np.zeros(len(x), dtype=bool)
    for tx, ty in set(zip((x // DEP_N).tolist(), (y // DEP_N).tolist())):
        m = (x // DEP_N == tx) & (y // DEP_N == ty)
        out[m] = _canada_mask(tx, ty)[y[m] % DEP_N, x[m] % DEP_N]
    return out


def _canada_mask(tx, ty):
    return canada_files.mask(tx * DEP_N, ty * DEP_N, DEP_N)


def covered(lat, lon):
    """True where a national bare-ground map is used."""
    return in_us(lat, lon) or bool(in_canada(lat, lon)[0])


def _down(canada):
    """Why this country's map is being skipped just now, or None."""
    until, reason = (_canada_down_until, _canada_down_reason) if canada else (_dep_down_until, _dep_down_reason)
    return reason if time.monotonic() < until else None


def _trip(canada, reason):
    """Skip this country's map for a while after a timeout."""
    global _dep_down_until, _dep_down_reason, _canada_down_until, _canada_down_reason
    if canada:
        _canada_down_until, _canada_down_reason = time.monotonic() + BREAKER_S, reason
    else:
        _dep_down_until, _dep_down_reason = time.monotonic() + BREAKER_S, reason


def _block_bbox(tx, ty):
    w = tx * DEP_N / DEP_PX - 180
    n = 90 - ty * DEP_N / DEP_PX
    return w, n - DEP_N / DEP_PX, w + DEP_N / DEP_PX, n


def _block_paths(tx, ty):
    name = f"{tx}_{ty}" + ("_ca" if _canada_mask(tx, ty).any() else "")      # blocks saved before Canada's map was used don't count
    return DEP_CACHE / f"{name}.npy", DEP_CACHE / f"{name}.json"


def _load_block(tx, ty):
    """A cached block if it's present and valid, else None (a damaged file is removed)."""
    path, _ = _block_paths(tx, ty)
    if not path.exists():
        return None
    try:
        a = np.load(path)
        if a.shape != (DEP_N, DEP_N) or a.dtype != np.float32:
            raise ValueError(f"bad block {a.shape} {a.dtype}")
        return a
    except Exception:
        path.unlink(missing_ok=True)
        return None


def block_info(tx, ty):
    """Cache metadata for a block: retrieval time and request details (older blocks have only the file time)."""
    path, meta = _block_paths(tx, ty)
    if meta.exists():
        try:
            return json.loads(meta.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"retrieved_utc": _utc(path.stat().st_mtime) if path.exists() else None, "cache_version": 0}


@lru_cache(maxsize=64)
def _cached_block(tx, ty):
    a = _load_block(tx, ty)
    if a is None:
        raise KeyError((tx, ty))
    return a


def _dep_block(tx, ty, deadline=None):
    """One 0.2° block of heights (meters, NaN where there is no data)."""
    try:
        return _cached_block(tx, ty)
    except KeyError:
        pass
    with _dep_lock:
        lock = _dep_locks.setdefault((tx, ty), threading.Lock())
    with lock:
        a = _load_block(tx, ty)
        if a is None:
            a = _fetch_block(tx, ty, deadline)
        return a


def _store_block(tx, ty, a, about):
    path, meta = _block_paths(tx, ty)
    buf = io.BytesIO()
    np.save(buf, a)
    _atomic_write(path, buf.getvalue())
    _atomic_write(meta, json.dumps({
        "cache_version": CACHE_VERSION, "retrieved_utc": _utc(time.time()), "bbox_wgs84": list(_block_bbox(tx, ty)),
        "grid": f"{DEP_N}x{DEP_N} at 1 arc-second", **about}).encode("utf-8"))
    return a


def _fetch_block(tx, ty, deadline):
    def timeout():
        left = _remaining(deadline)
        if left <= 0.5:
            raise DeadlineExceeded("no answer within the time limit")
        return min(6.0, left)

    canada = _canada_mask(tx, ty)
    if canada.any():
        return _fetch_block_canada(tx, ty, canada, timeout)
    try:
        a = usgs_files.read(tx * DEP_N, ty * DEP_N, DEP_N, timeout)
        return _store_block(tx, ty, a, {"service": usgs_files.URL, "via": "file", "interpolation": "none"})
    except Exception:
        pass                      # no file here, or S3 trouble: ask the live service
    return _fetch_block_live(tx, ty, deadline)


def _fetch_block_canada(tx, ty, canada, timeout):
    """A block with ground in Canada: Canada's map there, USGS across the border. Off the coast, where USGS may
    have no file, Canada's map is used too."""
    a = canada_files.read(tx * DEP_N, ty * DEP_N, DEP_N, timeout)
    if not canada.all():
        try:
            u = usgs_files.read(tx * DEP_N, ty * DEP_N, DEP_N, timeout)
            a = np.where(canada | np.isnan(u), a, u)
        except usgs_files.NoFile:
            pass
    return _store_block(tx, ty, a.astype(np.float32), {"service": canada_files.URL, "via": "canada", "interpolation": "bilinear"})


def _fetch_block_live(tx, ty, deadline):
    w, s, e, n = _block_bbox(tx, ty)
    params = dict(bbox=f"{w:.6f},{s:.6f},{e:.6f},{n:.6f}", bboxSR=4326, imageSR=4326,
                  size=f"{DEP_N},{DEP_N}", format="tiff", pixelType="F32", interpolation=DEP_INTERP, f="json")
    err, attempt = None, 0
    while True:
        left = _remaining(deadline)
        if left <= 0.5:
            raise DeadlineExceeded(f"no answer within the time limit (last error: {err})" if err else "no answer within the time limit")
        try:
            resp = requests.get(DEP_URL, params=params, headers=HEADERS, timeout=min(10.0, left))
            try:
                j = resp.json()
            except ValueError:
                raise RuntimeError(f"HTTP {resp.status_code} from USGS, not JSON: {resp.text[:80].strip()!r}")
            if "href" not in j:
                raise RuntimeError(j.get("error", {}).get("message", "no image"))
            r = requests.get(j["href"], headers=HEADERS, timeout=min(10.0, max(1.0, _remaining(deadline))))
            r.raise_for_status()
            a = np.asarray(Image.open(io.BytesIO(r.content)), dtype=np.float32)
            if a.shape != (DEP_N, DEP_N):
                raise RuntimeError(f"unexpected block size {a.shape}")
            a = np.where((a < -500) | (a > 9000), np.nan, a).astype(np.float32)
            return _store_block(tx, ty, a, {"service": DEP_URL, "via": "service", "interpolation": DEP_INTERP})
        except Exception as e:   # network hiccup or a busy server: try again while time remains
            err = e
            attempt += 1
            time.sleep(max(0.0, min(1.5 * attempt, _remaining(deadline) - 0.5)))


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


def _have_block(b):
    """True if the block is on hand; it stays in memory, so asking again doesn't re-read the file."""
    try:
        _cached_block(*b)
        return True
    except KeyError:
        return False


def _prefetch(blocks, deadline=None):
    blocks = [b for b in blocks if not _have_block(b)]
    if blocks:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda b: _dep_block(*b, deadline=deadline), blocks))


def elevations_3dep(lats, lons, deadline=None):
    """(3DEP heights in m at many points, bilinear between 1″ pixel centers, blocks used)."""
    fx, fy, need = _dep_blocks_for(lats, lons)
    _prefetch(need, deadline)
    x0, y0 = np.floor(fx).astype(int), np.floor(fy).astype(int)
    ax, ay = fx - x0, fy - y0

    def px(x, y):
        out = np.empty(len(x), dtype=float)
        bx, by = x // DEP_N, y // DEP_N
        for tx, ty in set(zip(bx.tolist(), by.tolist())):
            m = (bx == tx) & (by == ty)
            out[m] = _dep_block(tx, ty, deadline)[y[m] % DEP_N, x[m] % DEP_N]
        return out

    top = px(x0, y0) * (1 - ax) + px(x0 + 1, y0) * ax
    bot = px(x0, y0 + 1) * (1 - ax) + px(x0 + 1, y0 + 1) * ax
    return top * (1 - ay) + bot * ay, sorted(need)


def prefetch_area(lat, lon, radius_m, deadline_s=20.0):
    """Fetch every 3DEP block within radius_m of a point (for an all-around sweep), within a deadline."""
    canada = bool(in_canada(lat, lon)[0])
    if not (canada or in_us(lat, lon)) or _down(canada) is not None:
        return
    dlat = radius_m / 111_320 + 0.002
    dlon = dlat / max(0.1, math.cos(math.radians(lat)))
    lats = np.array([lat - dlat, lat - dlat, lat + dlat, lat + dlat, lat])
    lons = np.array([lon - dlon, lon + dlon, lon - dlon, lon + dlon, lon])
    _, _, need = _dep_blocks_for(lats, lons)
    xs = [b[0] for b in need]
    ys = [b[1] for b in need]
    try:
        _prefetch([(x, y) for x in range(min(xs), max(xs) + 1) for y in range(min(ys), max(ys) + 1)],
                  time.monotonic() + deadline_s)
    except DeadlineExceeded as e:
        _trip(canada, str(e))
    except Exception:
        pass  # each heading falls back to AWS tiles with its own reason


# ------------------------------------------------------------------ profiles
def destination(lat, lon, bearing_deg, dist_m):
    """Great-circle point dist_m from (lat, lon) along bearing_deg."""
    p1, l1, b = map(math.radians, (lat, lon, bearing_deg))
    d = dist_m / EARTH_R
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1),
                         math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540) % 360 - 180


def _meters_per_arcsec(lat):
    ns = math.pi * EARTH_R / (180 * 3600)
    return ns, ns * math.cos(math.radians(lat))


def profile_with_provenance(lat, lon, bearing_deg, length_m=4410, step_m=30, source="auto",
                            deadline_s=DEADLINE_S):
    """(distances m, heights m, provenance dict) along a bearing, starting at the tower."""
    dist = np.arange(0, length_m + step_m / 2, step_m, dtype=float)
    pts = [destination(lat, lon, bearing_deg, d) for d in dist]
    prov = {"tower_wgs84": [lat, lon], "bearing_deg": bearing_deg, "path": "great circle from the tower",
            "sampling_step_m": float(step_m), "length_m": float(dist[-1]), "points": int(len(dist)),
            "fallback_reason": None}
    reason = None
    canada = bool(in_canada(lat, lon)[0])
    name = "Canada's elevation map" if canada else "USGS 3DEP"
    if source in ("auto", "3dep") and (canada or in_us(lat, lon)):
        down = _down(canada)
        if down is not None:
            reason = f"{name} timed out in the last {BREAKER_S / 60:.0f} minutes ({down})"
        else:
            try:
                hgt, blocks = elevations_3dep([p[0] for p in pts], [p[1] for p in pts],
                                              time.monotonic() + deadline_s)
                if np.isfinite(hgt).all():
                    ns, ew = _meters_per_arcsec(lat)
                    infos = [block_info(*b) for b in blocks]
                    times = sorted(i["retrieved_utc"] for i in infos if i.get("retrieved_utc"))
                    live = sum(i.get("via") != "file" for i in infos)
                    prov.update({
                        "source": SOURCE_3DEP,
                        "product": "USGS 3D Elevation Program, " + (
                            "1 arc-second seamless files" if not live else
                            "dynamic elevation service (3DEPElevation ImageServer)" if live == len(infos) else
                            "1 arc-second seamless files and dynamic elevation service"),
                        "service": DEP_URL if live == len(infos) else usgs_files.URL,
                        "native_resolution": "varies by location (3DEP combines 1 m to 1 arc-second source DEMs)",
                        "output_resolution": f"1 arc-second grid ({ns:.1f} m N–S × {ew:.1f} m E–W here)",
                        "interpolation": ("" if not live else "bilinear when exported to the 1″ grid, then ") + "bilinear between grid cells",
                        "vertical_datum": "NAVD88 in the conterminous US (local datums elsewhere); meters",
                        "horizontal_datum": "WGS84 (EPSG:4326)",
                        "retrieved": (times[0] if times and times[0] == times[-1] else
                                      f"{times[0]} to {times[-1]}" if times else "unknown"),
                        "cache_blocks": len(blocks),
                    })
                    here = in_canada([p[0] for p in pts], [p[1] for p in pts])
                    if here.any():
                        whole = bool(here.all())
                        prov.update({
                            "source": SOURCE_CANADA if canada else SOURCE_3DEP,
                            "product": "Medium Resolution Digital Elevation Model (MRDEM), bare ground"
                                       + ("" if whole else ", with USGS 3D Elevation Program heights outside Canada"),
                            "service": canada_files.URL if whole else f"{canada_files.URL} and {usgs_files.URL}",
                            "native_resolution": "30 m" if whole else "30 m in Canada, varies in the US",
                            "interpolation": "bilinear from the 30 m map grid to the 1″ grid, then bilinear between grid cells",
                            "vertical_datum": "CGVD2013 in Canada" + ("" if whole else ", NAVD88 in the US") + "; meters",
                        })
                    return dist, hgt, prov
                reason = f"{name} has no data for part of this path"
            except DeadlineExceeded as e:
                reason = f"{name} didn't answer within {deadline_s:.0f} s ({e})"
                _trip(canada, str(e))
            except Exception as e:
                reason = f"{name} failed ({e})"
    hgt = np.array([elevation(*p) for p in pts])
    tiles = _aws_tiles_used(pts)
    times = sorted(_utc((CACHE_DIR / f"{ZOOM}_{x}_{y}.png").stat().st_mtime)
                   for x, y in tiles if (CACHE_DIR / f"{ZOOM}_{x}_{y}.png").exists())
    px = 2 * math.pi * EARTH_R * math.cos(math.radians(lat)) / (256 * 2 ** ZOOM)
    prov.update({
        "source": SOURCE_AWS,
        "product": f"AWS Terrain Tiles (Mapzen/Tilezen terrarium PNG), zoom {ZOOM}",
        "service": TILE_URL,
        "native_resolution": "varies: a blend of sources (3DEP/NED, SRTM, GMTED, ETOPO and others) by location",
        "output_resolution": f"zoom-{ZOOM} pixels (about {px:.1f} m here)",
        "interpolation": "bilinear between tile pixels",
        "vertical_datum": "meters above mean sea level as published; datums vary by contributing source",
        "horizontal_datum": "WGS84 Web Mercator tiles",
        "retrieved": (times[0] if times and times[0] == times[-1] else
                      f"{times[0]} to {times[-1]}" if times else "unknown"),
        "cache_tiles": len(tiles),
        "fallback_reason": reason,
    })
    return dist, hgt, prov


def profile_with_source(lat, lon, bearing_deg, length_m=4410, step_m=30, source="auto"):
    """(distances m, heights m, source name) along a bearing, starting at the tower."""
    d, h, prov = profile_with_provenance(lat, lon, bearing_deg, length_m, step_m, source)
    return d, h, prov["source"]


def profile(lat, lon, bearing_deg, length_m=4410, step_m=30):
    """Distances and heights in meters along a bearing, starting at the tower."""
    d, h, _ = profile_with_source(lat, lon, bearing_deg, length_m, step_m)
    return d, h


def parse_pro(text):
    """Parse an HFTA .PRO file. Returns (dist_m, height_m)."""
    d, h, _ = parse_pro_units(text)
    return d, h


def parse_pro_units(text):
    """Parse an HFTA .PRO file. Returns (dist_m, height_m, units) where units is
    "feet", "meters" or None (no header line: meters assumed, as HFTA does).
    Commas, tabs and semicolons between the two numbers are accepted."""
    text = text.lstrip("\ufeff")
    lines = [l.strip() for l in text.splitlines() if l.strip() and not l.lstrip().startswith(("#", ";"))]
    if not lines:
        raise ValueError("The profile file is empty.")
    header = lines[0].lower().strip(" ,;\t")
    has_header = header.startswith(("feet", "foot", "meters", "metres"))
    units = ("feet" if header.startswith(("feet", "foot")) else "meters") if has_header else None
    factor = 1 / 3.28084 if units == "feet" else 1.0
    rows = []
    for line in lines[1:] if has_header else lines:
        parts = line.replace(",", " ").replace(";", " ").split()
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
    # Returned at full density; profiles.reduce_profile fits it to the core's
    # 148-point budget without dropping ridges or the horizon.
    return arr[:, 0], arr[:, 1], units


def to_pro(dist_m, height_m):
    return "meters\n" + "".join(f"{d:12.1f} {h:8.1f}\n" for d, h in zip(dist_m, height_m))
