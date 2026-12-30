"""HFTA Web server: a thin FastAPI adapter around terrain_lab, plus the web page.

All calculations live in the terrain_lab package; this file only validates
HTTP input, maps errors to status codes and serves the static page.

Run with:  python server.py        (then open http://localhost:8502)
"""

import asyncio
import base64
import math
import multiprocessing
import os
import threading
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request as HTTPRequest
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator

import terrain_lab
from terrain_lab import area, land, model, parks, part, ready, sharpen, sota, update
from terrain_lab.model import Cancelled, InputError, TerrainUnavailable

# Re-exported for tools and tests that used the old single-file server.
ANGLES, BANDS, ANTENNAS, SOILS = model.ANGLES, model.BANDS, model.ANTENNAS, model.SOILS
_profile, _full = model._profile, model._full
STATIC = Path(__file__).resolve().parent / "static"

app = FastAPI(title="HF Terrain Lab", version=terrain_lab.MODEL_VERSION)


class Settings(BaseModel):
    """HTTP request body; mirrors terrain_lab.Request with the same limits."""
    model_config = ConfigDict(allow_inf_nan=False)
    lat: float | None = Field(None, ge=-85, le=85)
    lon: float | None = Field(None, ge=-180, le=180)
    brg: float = Field(45, ge=0, lt=360)
    ant: str = "3el"
    band: str = "20m"
    h_ft: float = Field(70, ge=0, le=2000)
    n: int = Field(1, ge=1, le=4)
    custom: str = ""               # custom heights in feet, e.g. "40 80*"
    soil: str = "average"
    dist_km: float = Field(4.4, ge=0.3, le=20)
    low: tuple[float, float] = (1.0, 10.0)
    high: tuple[float, float] = (10.0, 25.0)
    move_ft: float = Field(0, ge=0, le=5000)
    diffraction: bool = True
    profile_text: str | None = Field(None, max_length=1000000)
    mhz: float | None = Field(None, ge=1.8, le=30)   # exact frequency; checked against the band's edges
    long_path: bool = False        # score the path the long way around the globe
    region: str | None = Field(None, max_length=4)   # Figure of Merit target region (EU, JA, ...)
    pattern_text: str | None = Field(None, max_length=2000000)   # imported free-space pattern (ant = "custom")
    pattern_name: str | None = Field(None, max_length=200)
    base_ft: float = Field(4, ge=0, le=50)     # the experimental vertical only: height of its base, and its radials
    radials: int = Field(2, ge=1, le=200)
    eps: float | None = None                   # and with soil "usda", its estimated ground constants
    sigma_ms: float | None = None

    @model_validator(mode="after")
    def valid_windows(self):
        for lo, hi in (self.low, self.high):
            if not 0.25 <= lo < hi <= 90:
                raise ValueError("Angle windows must increase from 0.25° to 90°.")
        return self

    def to_request(self):
        return model.Request.from_dict(self.model_dump())


def _call(fn, *args, **kw):
    """Run a terrain_lab call, turning its errors into HTTP status codes."""
    try:
        return fn(*args, **kw)
    except InputError as e:
        raise HTTPException(400, str(e))
    except TerrainUnavailable as e:
        raise HTTPException(502, str(e))


def _antenna(s: Settings):
    return _call(model.antenna_setup, s.to_request())


@app.post("/api/analyze")
def analyze(s: Settings):
    return _call(model.analyze, s.to_request())


@app.post("/api/sweep")
async def sweep(request: HTTPRequest, s: Settings, step: int = Query(10, ge=5, le=45)):
    """Runs in a worker thread; stops between headings if the browser goes away."""
    stop = threading.Event()

    async def watch():
        while not stop.is_set():
            if await request.is_disconnected():
                stop.set()
                return
            await asyncio.sleep(0.25)

    watcher = asyncio.create_task(watch())
    try:
        return await run_in_threadpool(_call, model.sweep, s.to_request(), step, stop.is_set)
    except Cancelled:
        raise HTTPException(499, "Sweep stopped: the request was closed.")
    finally:
        stop.set()
        watcher.cancel()


@app.post("/api/heights")
async def heights(request: HTTPRequest, s: Settings):
    """Site score at a range of heights; stops if the browser goes away."""
    stop = threading.Event()

    async def watch():
        while not stop.is_set():
            if await request.is_disconnected():
                stop.set()
                return
            await asyncio.sleep(0.25)

    watcher = asyncio.create_task(watch())
    try:
        return await run_in_threadpool(_call, model.height_scan, s.to_request(), stop.is_set)
    except Cancelled:
        raise HTTPException(499, "Height scan stopped: the request was closed.")
    finally:
        stop.set()
        watcher.cancel()


class PlanSettings(Settings):
    bands: list[str] = Field(..., min_length=1, max_length=10)
    regions: list[str] = Field(..., min_length=1, max_length=7)
    max_ft: float = Field(100, ge=30, le=200)


@app.post("/api/plan")
async def plan(request: HTTPRequest, s: PlanSettings):
    """One tower height scored on every chosen band and region; stops if the browser goes away."""
    stop = threading.Event()

    async def watch():
        while not stop.is_set():
            if await request.is_disconnected():
                stop.set()
                return
            await asyncio.sleep(0.25)

    watcher = asyncio.create_task(watch())
    try:
        return await run_in_threadpool(_call, model.plan_station, s.to_request(), s.bands, s.regions, s.max_ft, stop.is_set)
    except Cancelled:
        raise HTTPException(499, "Plan stopped: the request was closed.")
    finally:
        stop.set()
        watcher.cancel()


@app.post("/api/sensitivity")
async def sensitivity(s: Settings):
    """Re-runs the analysis on slightly different readings of the terrain."""
    return await run_in_threadpool(_call, model.sensitivity, s.to_request())


class ProfileFile(BaseModel):
    text: str = Field(..., max_length=2000000)


@app.post("/api/profile/check")
def profile_check(p: ProfileFile):
    """What the server understood from an uploaded .PRO file, before analysis."""
    return _call(model.check_profile, p.text)


class PatternFile(BaseModel):
    text: str = Field(..., max_length=2000000)
    band: str | None = Field(None, max_length=8)   # MMANA models are run at this band's frequency
    mhz: float | None = None


@app.post("/api/pattern/check")
def pattern_check(p: PatternFile):
    """What the server read from an antenna pattern file (NEC output, EZNEC table, CSV, MMANA .maa)."""
    return _call(model.check_pattern, p.text, p.band, p.mhz)


@app.get("/api/find")
def find(q: str):
    try:
        return model.find(q)
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.get("/api/headings")
def headings(lat: float, lon: float):
    return model.headings(lat, lon)


@app.get("/api/elevation")
def elevation(lat: float, lon: float):
    return _call(model.elevation, lat, lon)


@app.get("/api/options")
def options():
    return {**model.options(), "area": area.available() is None, "version": update.version()}


@app.get("/api/update")
def newer():
    """The newer desktop app and how to get it, or null."""
    return update.check()


# ------------------------------------------------------------------ Analyze an area (only on your own computer)
class AreaSettings(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    ring: list[tuple[float, float]] | None = Field(None, min_length=3, max_length=500)   # the outline: latitude, longitude
    park: str = Field("", max_length=16)                    # or the number of a park or summit, for its own outline
    band: str = "20m"
    height_ft: float = Field(30, ge=6, le=200)
    regions: list[str] = Field([], max_length=8)
    detail: str = "normal"
    mode: str = "full"                                      # what to make: one of area.MODES
    name: str = Field("", max_length=80)


_jobs = {}
_job_lock = threading.Lock()


def _area(fn, *args):
    try:
        return fn(*args)
    except area.AreaError as e:
        raise HTTPException(400, str(e))


def _area_plan(s: AreaSettings):
    why = area.available()
    if why:
        raise HTTPException(503, why)
    if s.band not in BANDS:
        raise HTTPException(400, "Unknown band.")
    if s.park:
        p = _park(s.park)
        s.name = s.name or f"{p['id']} {p['name']}"[:80]
        ring, park = p["around"] if s.mode != "full" and "around" in p else p["rings"], p["id"]
    elif s.ring:
        ring, park = [list(q) for q in s.ring], None
    else:
        raise HTTPException(400, "Draw an area first.")
    if s.mode == sota.MODE:
        found, count = _parks(lambda r: parks.summits(r, sota.MOST), ring)
        return _area(sota.check, ring, s.band, s.height_ft, s.regions, s.detail, BANDS[s.band], found, count, park)
    return _area(area.check, ring, s.band, s.height_ft, s.regions, s.detail, BANDS[s.band], park, s.mode, area.MAX_BOX_KM2 if s.mode == "map" and park and "/" in park else area.MAX_KM2)


def _park(key):
    p = _parks(parks.park, key)
    return {**p, "around": sota.around(*p["top"], p["rings"])} if p["shape"] == "zone" else p


def _parks(fn, arg):
    why = area.available()
    if why:
        raise HTTPException(503, why)
    try:
        return fn(arg)
    except parks.NoPark as e:
        raise HTTPException(404, str(e))
    except area.ground.NotReached as e:
        raise HTTPException(502, str(e))


@app.get("/api/parks")
def park_find(q: str = Query(..., max_length=80)):
    """Parks and summits by number or by words of their name."""
    have = ready.places()
    return [{**p, "ready": p["id"] in have} for p in _parks(parks.find, q)]


@app.get("/api/summits")
def summits_in_view(w: float = Query(..., ge=-180, le=180), s: float = Query(..., ge=-90, le=90), e: float = Query(..., ge=-180, le=180), n: float = Query(..., ge=-90, le=90)):
    """The SOTA summits in a box, the highest first, to see where to draw an area."""
    found, count = _parks(lambda r: parks.summits(r, 300), [[s, w], [s, e], [n, e], [n, w]])
    return {"summits": [{**p, "land": land.known(p["id"])} for p in found], "count": count}


@app.get("/api/land")
def summit_land(ids: str = Query(..., max_length=6000), zone: bool = False):
    """Whether SOTA summits (their numbers, with commas) in the US are on public land. zone: the open public land that reaches into the first one's activation zone."""
    keys = ids.split(",")[:300]
    if zone:
        try:
            return {"within": land.within(_park(keys[0])["rings"]) if land.US.match(keys[0]) else []}
        except (ValueError, RuntimeError, OSError) as e:
            raise HTTPException(502, f"The map of public land isn't answering right now: {type(e).__name__}")
    have = _parks(lambda _: parks._others("SOTA"), None)
    return {"land": land.look({k: (have[k][2], have[k][3]) for k in keys if k in have})}


@app.get("/api/park/{key:path}")
def park_shape(key: str):
    """A park's outline, roads and trails, or a summit's activation zone and the square around it for SOTA mode."""
    p = _park(key)
    return {**p, "ready": p["id"] in ready.places(), **({"km2": area.size_km2(p["rings"])} if "/" in p["id"] else {})}


@app.get("/api/ready")
def ready_places():
    """The parks POTA Terrain has a finished map of: [number, latitude, longitude, name] each."""
    have = _parks(lambda _: ready.places(), None)
    names = parks.names() if have else {}
    return [[k, v[0], v[1], names.get(k, k)] for k, v in have.items()]


@app.get("/api/ready/at")
def ready_at(lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180)):
    """The park with a ready-made map that a clicked place lies in, or null."""
    return {"id": _parks(lambda q: ready.here(*q), (lat, lon))}


@app.get("/api/ready/{key}/preview")
def ready_preview(key: str):
    """The colors of a ready-made map, for the small one that turns in its popup."""
    return _parks(lambda k: ready.preview(k, BANDS[ready.BAND]), key)


@app.post("/api/ready/{key}")
def ready_open(key: str):
    """Opens a park's ready-made map as a saved area. One opened before is used again."""
    p = _parks(lambda k: ready.plan(k, BANDS[ready.BAND]), key)
    old = ready.kept(p["park"])
    return {"id": old} if old else _begin(ready.Job, p, p["name"])


@app.post("/api/area/check")
def area_check(s: AreaSettings):
    """How many spots, how far apart and about how long, before anything runs."""
    p = _area_plan(s)
    return {"summits": p.get("count"), "scored": len(p.get("summits", []))} | {k: p[k] for k in ("mode", "km2", "spacing_m", "points", "seconds", "times", "finer", "skip", "missing", "cores")}


@app.post("/api/area")
def area_start(s: AreaSettings):
    plan = _area_plan(s)
    return _begin(sota.Job if plan["mode"] == sota.MODE else area.Job, plan, s.name.strip())


def _begin(kind, plan, name):
    with _job_lock:
        if any(j.status == "running" for j in _jobs.values()):
            raise HTTPException(409, "Another area is still running. Stop it or let it finish first.")
        _jobs.clear()                          # finished ones are on disk
        sharpen.stop()                         # every core for the new one
        job = kind(plan, name)
        _jobs[job.id] = job
        job.start()
    return {"id": job.id}


@app.get("/api/area")
def area_list():
    done = area.saved()
    area.find_places(done)
    return {"running": next((k for k, j in _jobs.items() if j.status == "running" and not isinstance(j, part.Job)), None), "saved": done}


@app.get("/api/area/{key}")
def area_state(key: str):
    job = _jobs.get(key)
    return job.state() if job and not isinstance(job, part.Job) else _area(area.load, key)      # a map stays as it was while a part of it is scored


class Around(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    miles: float | Literal["zone"] = 0     # how far each way, or a summit's activation zone; 0 only asks how long each size would take
    zone: tuple[float, float, float, float] | None = None      # the zone's west, south, east and north ends
    band: str = "20m"
    height_ft: float = Field(30, ge=6, le=200)
    regions: list[str] = Field([], max_length=8)


@app.post("/api/area/{key}/part")
def area_part(key: str, a: Around):
    """Score the land around one spot of a 3D map."""
    why = area.available()
    if why:
        raise HTTPException(503, why)
    if a.band not in BANDS:
        raise HTTPException(400, "Unknown band.")
    d = _area(area.load, key)
    plans = _area(part.check, d, a.lat, a.lon, a.band, a.height_ft, a.regions, BANDS[a.band], a.zone)
    if not a.miles:
        return {"sizes": [{"miles": m, "points": p["points"], "seconds": p["seconds"]} for m, p in plans.items()]}
    if a.miles not in plans:
        raise HTTPException(400, "Unknown size.")
    return _begin(part.Job, plans[a.miles], d)


@app.get("/api/area/{key}/part")
def area_part_state(key: str):
    """How far the scoring of a part is."""
    job = _jobs.get(key)
    if not isinstance(job, part.Job):
        raise HTTPException(404, "Nothing is being scored.")
    return {"status": job.status, "message": job.message, "error": job.error, "done": job.done, "points": job.plan["points"]}


@app.get("/api/area/{key}/heights")
def area_heights(key: str, box: str | None = Query(None, max_length=120)):
    """Elevation for the 3D view, or for a box "west,south,east,north" around the area (a 3D print), as plain 32-bit numbers row by row from the north-west."""
    why = area.available()
    if why:
        raise HTTPException(503, why)
    d = _area(area.load, key)
    try:
        edge = tuple(map(float, box.split(","))) if box else None
        if edge and (len(edge) != 4 or not all(map(math.isfinite, edge))):
            raise ValueError
    except ValueError:
        raise HTTPException(422, "The box has to be four numbers: west, south, east, north.")
    try:
        edges, nx, ny, z = _area(area.heights, d, 1000, edge)
    except area.ground.NotReached as e:
        raise HTTPException(502, str(e))
    return Response(z.tobytes(), media_type="application/octet-stream",
                    headers={"X-Bounds": ",".join(map(str, edges)), "X-Columns": str(nx), "X-Rows": str(ny)})


@app.get("/api/area/{key}/toward")
def area_toward(key: str):
    """The scores of a finished area toward each of its targets, one signed byte each in tenths of a dB."""
    return Response(_area(area.toward, key), media_type="application/octet-stream")


@app.get("/api/area/{key}/spot")
def area_spot(key: str, lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180)):
    """The score of one more place in a finished area, toward each of its parts of the world."""
    why = area.available()
    if why:
        raise HTTPException(503, why)
    try:
        return _area(area.spot, _area(area.load, key), lat, lon)
    except area.ground.NotReached as e:
        raise HTTPException(502, str(e))


class Places(BaseModel):
    places: list[tuple[float, float]] = Field(..., min_length=1, max_length=20)      # latitude, longitude


@app.post("/api/area/{key}/spots")
def area_spots(key: str, p: Places):
    """The same for a few places at once, on the quick engine: the best ones along roads and trails."""
    why = area.available()
    if why:
        raise HTTPException(503, why)
    try:
        return _area(area.spots, _area(area.load, key), p.places)
    except area.ground.NotReached as e:
        raise HTTPException(502, str(e))


@app.get("/api/area/{key}/salt")
def area_salt(key: str, lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180)):
    """What salt water close to one place in a finished area does for a vertical, or null."""
    why = area.available()
    if why:
        raise HTTPException(503, why)
    d = _area(area.load, key)
    try:
        return area.salt_near(d, lat, lon)
    except Exception as e:                                  # an extra: the scores must not depend on the water map being reachable
        raise HTTPException(502, f"The water map couldn't be read: {e}")


class Shore(BaseModel):
    places: list[tuple[float, float]] = Field(..., min_length=1, max_length=20000)      # latitude, longitude


@app.post("/api/area/{key}/shore")
def area_shore(key: str, p: Shore):
    """The best of these places for a vertical at the edge of salt water, for each target. Empty where there is no salt water."""
    d = _area(area.load, key)
    try:
        return area.shore(d, p.places) if d["targets"] else {}
    except Exception as e:                                  # an extra, like the note for one place
        raise HTTPException(502, f"The water map couldn't be read: {type(e).__name__}")


@app.get("/api/area/{key}/summits")
def area_summits(key: str):
    """The SOTA summits in a finished area, with their stats. Each one's activation zone comes from /api/park, or from the area itself in SOTA mode."""
    d = _area(area.load, key)
    found, count = _parks(lambda r: parks.summits(r, sota.MOST if d["mode"] == sota.MODE else 60), d["ring"])
    return {"summits": [{**p, "land": land.known(p["id"])} for p in found], "count": count}


@app.post("/api/area/{key}/stop")
def area_stop(key: str):
    if key in _jobs:
        _jobs[key].stop.set()
    return {"ok": True}


class Sharper(BaseModel):
    level: int
    tiles: list[tuple[int, int]] = Field([], max_length=sharpen.MOST)
    soon: bool = False                     # only get ready


@app.post("/api/area/{key}/sharpen")
def area_sharpen(key: str, s: Sharper):
    """Finer scores where the page is zoomed in: the tiles that are ready, and how many are still being worked on."""
    why = area.available()
    if why:
        raise HTTPException(503, why)
    if any(j.status == "running" for j in _jobs.values()):
        raise HTTPException(409, "Another area is running.")
    ready, left = _area(sharpen.look, _area(area.load, key), s.level, s.tiles, s.soon)
    return {"left": left, "tiles": [[i, j, base64.b64encode(v).decode()] for (i, j), v in ready.items()]}


class AreaName(BaseModel):
    name: str = Field("", max_length=80)


@app.post("/api/area/{key}/name")
def area_rename(key: str, s: AreaName):
    """The person's own name for a saved area."""
    _area(area.rename, key, s.name)
    return {"ok": True}


@app.delete("/api/area/{key}")
def area_delete(key: str):
    _area(area.forget, key)
    return {"ok": True}


@app.get("/area")
def area_page():
    return FileResponse(STATIC / "area.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


def leave():
    """Quits at once when the window is closed or Ctrl+C is pressed, also in the middle of a download."""
    area.ground.leaving.set()
    for j in list(_jobs.values()):
        j.stop.set()
    for j in list(_jobs.values()):                          # they send their workers home and clear up after themselves
        j.thread.join(4)
    sharpen.stop()
    for p in multiprocessing.active_children():
        p.terminate()
    print("Stopped.", flush=True)
    os._exit(0)                                             # without waiting for what is still on its way


if __name__ == "__main__":
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"),
                port=int(os.environ.get("PORT", "8502")), timeout_graceful_shutdown=2)
    leave()
