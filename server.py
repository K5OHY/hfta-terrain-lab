"""HFTA Web server: a thin FastAPI adapter around terrain_lab, plus the web page.

All calculations live in the terrain_lab package; this file only validates
HTTP input, maps errors to status codes and serves the static page.

Run with:  python server.py        (then open http://localhost:8502)
"""

import asyncio
import os
import threading
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request as HTTPRequest
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator

import terrain_lab
from terrain_lab import model
from terrain_lab.model import Cancelled, InputError, TerrainUnavailable

# Re-exported for tools and tests that used the old single-file server.
ANGLES, BANDS, ANTENNAS, SOILS = model.ANGLES, model.BANDS, model.ANTENNAS, model.SOILS
_profile, _full = model._profile, model._full
STATIC = Path(__file__).resolve().parent / "static"

app = FastAPI(title="HFTA Web", version=terrain_lab.MODEL_VERSION)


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
    region: str | None = Field(None, max_length=4)   # Figure of Merit target region (EU, JA, ...)
    pattern_text: str | None = Field(None, max_length=2000000)   # imported free-space pattern (ant = "custom")
    pattern_name: str | None = Field(None, max_length=200)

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
    return model.options()


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    # Browsers must ask before reusing the page, or they keep showing an old one after an update.
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


if __name__ == "__main__":
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"),
                port=int(os.environ.get("PORT", "8502")))
