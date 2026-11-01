"""HFTA Web server: a small JSON API around the OpenHFTA engine, plus the web page.

Run with:  python server.py        (then open http://localhost:8502)
"""

import os
from functools import lru_cache
from pathlib import Path

import numpy as np
import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict, model_validator

import analysis
import engine
import highangle
import places
import terrain
import vertical

FT_PER_M = engine.FT_PER_M
BANDS = {"160m": 1.83, "80m": 3.65, "60m": 5.36, "40m": 7.1, "30m": 10.1, "20m": 14.2,
         "17m": 18.1, "15m": 21.2, "12m": 24.9, "10m": 28.4}
ANTENNAS = {  # id -> (label, OpenHFTA type; None for verticals)
    "dipole": ("Dipole", "Dipole"),
    "2el": ("2-element Yagi", "2-el Yagi"),
    "3el": ("3-element Yagi", "3-el Yagi"),
    "4el": ("4-element Yagi", "4-el Yagi"),
    "5el": ("5-element Yagi", "5-el Yagi"),
    "6el": ("6-element Yagi", "6-el Yagi"),
    "8el": ("8-element Yagi", "8-el Yagi"),
}
# Verticals (our own experimental model, vertical.py) are hidden unless ENABLE_VERTICALS=1.
ENABLE_VERTICALS = os.environ.get("ENABLE_VERTICALS", "0") == "1"
if ENABLE_VERTICALS:
    for _k, (_label, _len, _mode) in vertical.VERTICALS.items():
        ANTENNAS[_k] = (_label, None)
SOILS = {k.lower().replace(", ", "-").replace(" ", "-"): k for k in engine.SOIL_TYPES}
SELECTED_ANGLES = [1, 2, 3, 5, 7, 10, 15, 20, 25, 30, 35, 45, 60, 90]
ANGLES = highangle.FULL  # 0.25-90° in 0.25° steps
STATIC = Path(__file__).resolve().parent / "static"

app = FastAPI(title="HFTA Web")


SLOPE_OVER_M = 1000.0  # "ground in front" is the average slope over the first km
_profiles = {}


def _profile(lat, lon, brg, length_m):
    """(dist m, height m, source); a 3DEP miss that fell back to AWS isn't cached."""
    key = (lat, lon, brg, length_m)
    if key in _profiles:
        return _profiles[key]
    step = max(30.0, length_m / (engine.MAX_POINTS - 1))
    res = terrain.profile_with_source(lat, lon, brg, length_m, step)
    if not (res[2] == terrain.SOURCE_AWS and terrain.in_us(lat, lon)):
        if len(_profiles) > 4000:
            _profiles.clear()
        _profiles[key] = res
    return res


@lru_cache(maxsize=4096)
def _pattern(d_ft, h_ft, heights_ft, phases, freq, ant, soil, diff, move_ft):
    return engine.pattern(np.array(d_ft), np.array(h_ft), list(heights_ft), list(phases),
                          freq, ant, soil, diff, move_ft)


def _moved(d_m, h_m, move_m):
    """The profile with the tower moved back onto flat ground (as HFTA does)."""
    if move_m <= 0:
        return np.asarray(d_m), np.asarray(h_m)
    return np.concatenate([[0.0], np.asarray(d_m) + move_m]), np.concatenate([[h_m[0]], h_m])


@lru_cache(maxsize=4096)
def _full(d_m, h_m, heights_ft, phases, freq, ant_id, soil, diff, move_ft):
    """(terrain dB, flat dB, info) at ANGLES for any antenna."""
    d_m, h_m = np.array(d_m), np.array(h_m)
    flat_m = np.full(len(h_m), h_m[0])
    epsr, sigma = engine.SOIL_TYPES[soil]
    dm, hm = _moved(d_m, h_m, move_ft / FT_PER_M)
    if ant_id in vertical.VERTICALS:
        h = heights_ft[0] / FT_PER_M
        g, _, used, note = vertical.pattern_db(dm, hm, ant_id, h, freq, epsr, sigma, diff)
        _, f, _, _ = vertical.pattern_db(d_m, flat_m, ant_id, h, freq, epsr, sigma, diff)
        return g, f, {"kind": "vertical", "used_ft": round(used * FT_PER_M, 1), "note": note}
    ant = ANTENNAS[ant_id][1]
    d_ft, h_ft = tuple(d_m * FT_PER_M), tuple(h_m * FT_PER_M)
    ge = _pattern(d_ft, h_ft, heights_ft, phases, freq, ant, soil, diff, move_ft)
    fe = _pattern(d_ft, tuple(np.full(len(d_ft), h_ft[0])), heights_ft, phases, freq, ant, soil, diff, 0.0)
    g, f = highangle.extend(dm, hm, np.full(len(hm), hm[0]), engine.ANGLES, ge, fe,
                            list(heights_ft), list(phases), freq, ant, epsr, sigma)
    return g, f, {"kind": "horizontal", "used_ft": None, "note": ""}


def _r(x, n=2):
    return [round(float(v), n) for v in x]


class Settings(BaseModel):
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

    @model_validator(mode="after")
    def valid_windows(self):
        for lo, hi in (self.low, self.high):
            if not 0.25 <= lo < hi <= 90:
                raise ValueError("Angle windows must increase from 0.25° to 90°.")
        return self


def _antenna(s: Settings):
    if s.ant not in ANTENNAS:
        raise HTTPException(400, f"Unknown antenna {s.ant}")
    if s.band not in BANDS:
        raise HTTPException(400, f"Unknown band {s.band}")
    if s.ant in vertical.VERTICALS:   # one vertical; its height is the base or feedpoint height
        return [max(0.0, s.h_ft)], [1]
    if s.custom.strip():
        heights, phases = [], []
        for tok in s.custom.replace(",", " ").split():
            try:
                heights.append(float(tok.rstrip("*")))
            except ValueError:
                raise HTTPException(400, "Custom heights must be numbers, e.g. 40, 80")
            phases.append(-1 if tok.endswith("*") else 1)
        if not 1 <= len(heights) <= 4:
            raise HTTPException(400, "Enter 1 to 4 custom heights")
    else:
        n = s.n
        heights = [s.h_ft * (i + 1) / n for i in range(n)]
        phases = [1] * n
    if any(not np.isfinite(h) or not 0 < h <= 2000 for h in heights):
        raise HTTPException(400, "Horizontal antenna heights must be greater than 0 and no more than 2000 ft.")
    return heights, phases


def _soil(s):
    if s.soil not in SOILS:
        raise HTTPException(400, "Choose a listed ground type.")
    return SOILS[s.soil]


@app.post("/api/analyze")
def analyze(s: Settings):
    heights, phases = _antenna(s)
    freq = BANDS[s.band]
    soil = _soil(s)

    if s.profile_text:
        try:
            d_m, h_m = terrain.parse_pro(s.profile_text)
        except ValueError as e:
            raise HTTPException(400, str(e))
        source = "Profile file"
    else:
        if s.lat is None or s.lon is None:
            raise HTTPException(400, "Missing location")
        try:
            d_m, h_m, source = _profile(round(s.lat, 5), round(s.lon, 5), round(s.brg % 360, 1),
                                        round(s.dist_km, 1) * 1000)
        except Exception as e:
            raise HTTPException(502, f"Couldn't read terrain: {e}")

    gain, flat, info = _full(tuple(d_m), tuple(h_m), tuple(heights), tuple(phases), freq, s.ant,
                             soil, s.diffraction, s.move_ft)
    angles = ANGLES
    if info["kind"] == "vertical":
        heights = [info["used_ft"]]

    d_low = analysis.mean_delta(gain, flat, angles, *s.low)
    d_high = analysis.mean_delta(gain, flat, angles, *s.high)
    heading = f"{places.compass_name(s.brg)}"
    tone, text = analysis.verdict(d_low, *s.low, heading if not s.profile_text else "this profile")
    idx = [int(np.argmin(abs(angles - a))) for a in SELECTED_ANGLES]
    # Peaks over the full 0.25-90° range; above 34.5° a horizontal peak comes from
    # the simpler continuation model and is flagged as an estimate.
    pk, fpk = int(np.argmax(gain)), int(np.argmax(flat))
    horiz = info["kind"] == "horizontal"
    warnings = []
    if info["kind"] == "horizontal":
        warnings.append("Generic antenna model; element count alone does not specify a manufacturer's pattern.")
        model_label = "OpenHFTA · generic antenna"
        model_note = "Up to 34.5° the curve is OpenHFTA. The dotted continuation above 34.5° is experimental and has not been validated against HFTA or measurements; a peak found there is marked ≈."
    else:
        model_label = "Experimental vertical model"
        model_note = "Exploratory estimate. Radial-system loss, feed-line effects, mutual coupling and nearby structures are not modeled. Not yet independently validated."
    if info["note"]:
        warnings.append(info["note"])
    if len(heights) > 1:
        warnings.append("Stack model omits mutual coupling and feed-system losses.")
    if source == terrain.SOURCE_AWS and s.lat is not None and terrain.in_us(s.lat, s.lon):
        warnings.append("USGS terrain was unavailable; AWS Terrain Tiles were used instead.")

    return {
        "label": ANTENNAS[s.ant][0], "freq": freq, "soil": soil, "source": source,
        "kind": info["kind"], "note": info["note"],
        "model_from": 34.75 if info["kind"] == "horizontal" else 0.25,
        "model": {"label": model_label, "note": model_note, "experimental": info["kind"] == "vertical", "core_max_deg": 34.5 if info["kind"] == "horizontal" else None},
        "warnings": warnings,
        "heights_ft": _r(heights, 1), "phases": phases,
        "profile": {"d_m": _r(d_m, 1), "h_m": _r(h_m, 1)},
        "angles": _r(angles), "gain": _r(gain), "flat": _r(flat), "delta": _r(gain - flat, 1),
        "summary": {
            "peak": [round(float(gain[pk]), 1), float(angles[pk])],
            "flat_peak": [round(float(flat[fpk]), 1), float(angles[fpk])],
            "peak_at_edge": pk == len(angles) - 1, "flat_peak_at_edge": fpk == len(angles) - 1,
            "peak_estimate": bool(horiz and angles[pk] > 34.5),
            "flat_peak_estimate": bool(horiz and angles[fpk] > 34.5),
            "peak_scope": "OpenHFTA" if horiz else "experimental",
            "low_delta": None if d_low is None else round(d_low, 1),
            "high_delta": None if d_high is None else round(d_high, 1),
            "slope_deg": round(analysis.ground_slope(d_m, h_m, SLOPE_OVER_M), 2),
            "slope_over_km": round(min(SLOPE_OVER_M, float(d_m[-1])) / 1000, 1),
            "horizon_deg": round(analysis.horizon_angle(d_m, h_m, max(max(heights), 1) / FT_PER_M), 1),
            "verdict": {"tone": tone, "text": text},
        },
        "lobes": {"terrain": analysis.lobes(gain, angles), "flat": analysis.lobes(flat, angles)},
        "nulls": analysis.deep_nulls(gain, angles),
        "selected": [{"angle": a, "terrain": round(float(gain[i]), 1),
                      "flat": round(float(flat[i]), 1),
                      "method": "experimental" if info["kind"] == "vertical" or a > 34.5 else "OpenHFTA",
                      "diff": round(float(gain[i] - flat[i]), 1)}
                     for a, i in zip(SELECTED_ANGLES, idx)],
        "spacing_m": round(float(d_m[1] - d_m[0]), 1) if len(d_m) > 1 else 0,
    }


@app.post("/api/sweep")
def sweep(s: Settings, step: int = Query(10, ge=5, le=45)):
    if s.lat is None or s.lon is None:
        raise HTTPException(400, "Missing location")
    heights, phases = _antenna(s)
    brs, rows = list(range(0, 360, step)), []
    terrain.prefetch_area(s.lat, s.lon, s.dist_km * 1000)
    for b in brs:
        d_m, h_m, _ = _profile(round(s.lat, 5), round(s.lon, 5), float(b), round(s.dist_km, 1) * 1000)
        g, f, _ = _full(tuple(d_m), tuple(h_m), tuple(heights), tuple(phases), BANDS[s.band], s.ant,
                        _soil(s), s.diffraction, s.move_ft)
        rows.append(_r(g - f, 1))
    return {"bearings": brs, "angles": _r(ANGLES), "delta": rows}


@app.get("/api/find")
def find(q: str):
    try:
        lat, lon, label = places.find(q)
    except ValueError as e:
        raise HTTPException(404, str(e))
    return {"lat": round(lat, 5), "lon": round(lon, 5), "label": label}


@app.get("/api/headings")
def headings(lat: float, lon: float):
    return [{"name": name, "deg": round(places.bearing_to(lat, lon, *pt)) % 360}
            for name, pt in places.DX_AREAS.items()]


@app.get("/api/elevation")
def elevation(lat: float, lon: float):
    try:
        return {"m": round(terrain.elevation(lat, lon), 1)}
    except Exception as e:
        raise HTTPException(502, f"Couldn't read terrain: {e}")


@app.get("/api/options")
def options():
    return {"antennas": [{"id": k, "label": v[0],
                          "kind": "vertical" if k in vertical.VERTICALS else "horizontal",
                          "height": (vertical.HEIGHT_LABEL[vertical.VERTICALS[k][2]]
                                     if k in vertical.VERTICALS else "Height")}
                         for k, v in ANTENNAS.items()],
            "bands": list(BANDS), "soils": [{"id": k, "label": v} for k, v in SOILS.items()]}


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


if __name__ == "__main__":
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"),
                port=int(os.environ.get("PORT", "8502")))
