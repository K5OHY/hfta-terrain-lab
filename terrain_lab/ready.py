"""Ready-made maps: whole parks that POTA Terrain (https://k5ohy.github.io/pota-terrain) has scored already, for 20 m and a dipole at 30 ft.

places.json there lists them. A park's scores are in g/<area>-<park>.gz (toward the US population) and q/<area>-<park>.gz (toward each
distant region), a grid of 144 by 92 over the park. Opened here one becomes a saved area like any other, which can be sharpened.
"""
import gzip
import json
import math
import multiprocessing
import shutil
import tempfile
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import area, cities, engine, ground, parks, sota

BAND, HEIGHT_FT = "20m", 30
AT_ONCE = 30                                         # blocks of elevation: a bigger park only gets the ground around its best and worst spots
MOST = 300                                           # columns or rows of a map put together from several
REGIONS = ("EU", "JA", "SA", "AF", "OC", "AS")      # the order of the grids in q/


@lru_cache(maxsize=1)
def _places(day):
    raw = parks._fetch("places.json", 7 * 86400)
    if raw is None:
        raise parks.NoPark("The list of ready-made maps isn't there.")       # and so not remembered: the next look tries again
    return {r[0]: tuple(r[1:]) for r in json.loads(raw)}


def places():
    """{number: (latitude, longitude, area)} of the parks that have a map. Empty while the list can't be reached."""
    try:
        return _places(parks.today())
    except (parks.NoPark, ValueError):
        return {}


def read(g, q):
    """The two files of a park: (edges [west, south, east, north], columns, rows, {target: dB from the north-west, NaN where nothing is scored})."""
    out = {}
    for raw, ids, step in ((g, (cities.KEY,), .1), (q, REGIONS, .5)):
        b = gzip.decompress(raw)
        nx, ny, n = (int(v) for v in np.frombuffer(b, "<u2", 3))
        head = json.loads(b[6:6 + n])
        if out and (size, edges) != ((nx, ny), head["bb"]):
            raise parks.NoPark("This park's ready-made map can't be read. Score it here instead.")
        size, edges = (nx, ny), head["bb"]
        v = np.frombuffer(b, np.int8, len(ids) * nx * ny, 6 + n).reshape(len(ids), -1)
        out.update({k: np.where(row == area.NONE, np.nan, row * step) for k, row in zip(ids, v)})
    return edges, *size, out


def together(parts):
    """Several maps from read() as one, for a park across a state line, on a grid as fine as the finest of them."""
    if len(parts) == 1:
        return parts[0]
    E = np.array([p[0] for p in parts])
    w, s, e, n = *E[:, :2].min(0), *E[:, 2:].max(0)
    dx, dy = min((p[0][2] - p[0][0]) / p[1] for p in parts), min((p[0][3] - p[0][1]) / p[2] for p in parts)
    nx, ny = (max(2, min(MOST, round(v))) for v in ((e - w) / dx, (n - s) / dy))
    lon, lat = w + (np.arange(nx) + .5) / nx * (e - w), n - (np.arange(ny) + .5) / ny * (n - s)
    out = {k: np.full((ny, nx), np.nan) for k in parts[0][3]}
    for (pw, ps, pe, pn), px, py, scores in parts:
        c, r = np.floor((lon - pw) / (pe - pw) * px).astype(int), np.floor((pn - lat) / (pn - ps) * py).astype(int)
        i, j = np.flatnonzero((c >= 0) & (c < px)), np.flatnonzero((r >= 0) & (r < py))
        at = np.ix_(j, i)
        for k, v in scores.items():
            new = v.reshape(py, px)[np.ix_(r[j], c[i])]
            out[k][at] = np.where(np.isnan(new), out[k][at], new)
            q = np.flatnonzero(~np.isnan(v))               # and none is lost where a park is narrower than the new squares
            to = (((n - pn) + (q // px + .5) / py * (pn - ps)) / (n - s) * ny).astype(int), ((pw - w + (q % px + .5) / px * (pe - pw)) / (e - w) * nx).astype(int)
            out[k][to] = np.where(np.isnan(out[k][to]), v[q], out[k][to])
    return [float(v) for v in (w, s, e, n)], nx, ny, {k: v.ravel() for k, v in out.items()}


def plan(key, mhz):
    """What a Job needs to know, like area.check() for a run of the engine."""
    key = parks.number(key) or key
    where = places().get(key)
    if not where:
        raise parks.NoPark(f"POTA Terrain has no ready-made map of {key}. Score it here instead.")
    raw = [[parks._fetch(f"{k}/{a}-{key}.gz", parks.KEEP_S) for k in "gq"] for a in parks.areas(key, where[2])]
    raw = [r for r in raw if None not in r]
    if not raw:
        raise parks.NoPark(f"POTA Terrain has no ready-made map of {key}. Score it here instead.")
    (w, s, e, n), nx, ny, scores = together([read(*r) for r in raw])
    p = parks.park(key)
    ring = p["rings"] if p["shape"] == "outline" else [[[s, w], [n, w], [n, e], [s, e]]]
    T, missing = area.targets((s + n) / 2, (w + e) / 2, BAND, list(scores))
    if not T:
        raise parks.NoPark("There's no signal data for this park.")
    k = math.cos(math.radians((s + n) / 2))
    if np.isnan(scores[T[0]["id"]]).all():
        raise parks.NoPark("There are no scores in this park's ready-made map. Score it here instead.")
    return {"mode": "full", "ring": ring, "park": key, "name": f"{key} {p['name']}"[:80], "km2": area.size_km2(ring), "nx": nx, "ny": ny,
            "spacing_m": round(math.sqrt((e - w) * k * (n - s) / nx / ny) * 111320), "points": int((~np.isnan(scores[T[0]["id"]])).sum()), "bounds": [w, s, e, n],
            "scores": np.array([scores[t["id"]] for t in T]), "targets": T, "missing": missing, "cores": area.workers(),
            "band": BAND, "mhz": mhz, "height_ft": HEIGHT_FT, "detail": "quick"}


def here(lat, lon):
    """The number of the park with a ready-made map that a place lies in, or None. Only the closest few are looked at, so the far end of a very long park can be missed."""
    k = math.cos(math.radians(lat))
    near = sorted((math.hypot(v[0] - lat, (v[1] - lon) * k), key) for key, v in places().items() if abs(v[0] - lat) < .6)[:6]
    for far, key in near:
        if far > .6:
            break
        try:
            p = parks.park(key)
        except (parks.NoPark, ground.NotReached):
            continue
        if p["shape"] == "outline" and area.inside(p["rings"], np.array([lat]), np.array([lon]))[0]:
            return key
    return None


def preview(key, mhz):
    """The colors of a park's ready-made map for a small picture of it: tenths of a dB, averaged over the targets, None where nothing is scored."""
    p = plan(key, mhz)
    score = p["scores"].mean(0)
    return {"bounds": p["bounds"], "nx": p["nx"], "ny": p["ny"], "cells": [None if math.isnan(v) else round(v * 10) for v in score.tolist()]}


def kept(key):
    """The number of the saved area this park was opened as before, or None."""
    for a in area.saved():
        if a["name"].startswith(key + " "):
            d = area.load(a["id"])
            if d.get("ready") and d.get("park") == key and (d.get("whole") or len(parks.areas(key, "")) == 1):      # version 0.9.11 took one state's part
                return a["id"]
    return None


class Job(area.Job):
    """Gets the land for the 3D view, and makes the lists of spots from the scores there are."""

    def _work(self):
        p, T = self.plan, self.plan["targets"]
        (w, s, e, n), nx, ny, each = p["bounds"], p["nx"], p["ny"], p["scores"]
        lon, lat = (a.ravel() for a in np.meshgrid(w + (np.arange(nx) + .5) / nx * (e - w), n - (np.arange(ny) + .5) / ny * (n - s)))
        score = each.mean(0)
        with self.lock:                                    # the colors show while the land is on its way
            self.result.update(ready=True, whole=True, bounds=p["bounds"])
            self.score, self.done = score, p["points"]
        use = ~np.isnan(score)
        whole = ground.blocks(*area._margin(p["bounds"])) <= AT_ONCE
        # the highest of thousands of points are partly luck, so the ones on the lists are scored again, with the ground around them
        apart, few = max(60.0, 2.5 * p["spacing_m"]), lambda n: n if whole else math.ceil(n / 3)
        picks = [[area.pick(v, lat, lon, few(k), apart, sign) for k, sign in ((most, 1), (area.ENDED, -1))] for v, most in [(score, area.LEADERS), *((row, area.SHOWN) for row in each)]]
        spots = list(dict.fromkeys(i for q in picks for i in q[0] + q[1]))
        if whole:
            G = ground.Ground(*area._margin(p["bounds"]), stop=self.stop.is_set, progress=lambda a, b: setattr(self, "message", f"Getting the elevation, part {a} of {b}"))
            lands = [(G, spots)]
        else:                                              # a park as big as a state: only the ground around those places
            lands = self._pieces(spots, lat, lon)
        of = {i: G for G, some in lands for i in some}
        self.message = "Checking the best and worst spots"
        final = self._again(lands, lat, lon)
        if self.stop.is_set():
            return
        src = {i: int(G.src[tuple(v[0] for v in G.index(lat[i:i + 1], lon[i:i + 1]))]) for i, G in of.items()}

        def spot(i):
            v, k = final[i], ground.ORDER[min(src[i], len(ground.ORDER) - 1)]
            return {"lat": round(float(lat[i]), 6), "lon": round(float(lon[i]), 6), "db": round(sum(v) / len(T), 1), "each": {t["id"]: round(x, 1) for t, x in zip(T, v)},
                    "ground_ft": round(float(of[i].at(lat[i:i + 1], lon[i:i + 1])[0]) * engine.FT_PER_M),
                    "source": k, "off_db": area.error_db(ground.SOURCES[k]["kind"] if src[i] < len(ground.ORDER) else "", 1.0, len(T) < 3)}

        def ends(picks, value):
            best = sorted(picks[0], key=lambda i: -value(final[i]))[:area.SHOWN]
            return {"best": [spot(i) for i in best], "worst": [spot(i) for i in sorted(picks[1], key=lambda i: value(final[i])) if i not in best]}
        self.each = np.where(np.isnan(each), area.NONE, np.clip(np.nan_to_num(each) * 10, -127, 127).round()).astype(np.int8)
        if whole:
            r, c = lands[0][0].index(lat, lon)
            from_, v = lands[0][0].src[r, c][use], score[use]
        else:
            from_, v = np.array(list(src.values())), score[use]
        with self.lock:
            self.result.update(ends(picks[0], sum), by={t["id"]: ends(picks[k + 1], lambda v, k=k: v[k]) for k, t in enumerate(T)} if len(T) > 1 else {}, cover=all(G.cover_ok for G, _ in lands), skipped={},
                               sources=[{"id": k, **ground.SOURCES[k], "share": round(float((from_ == i).mean()), 3)} for i, k in enumerate(ground.ORDER) if (from_ == i).any()],
                               spread={"low": round(float(np.percentile(v, 5)), 1), "middle": round(float(np.median(v)), 1), "high": round(float(np.percentile(v, 95)), 1)})

    def _pieces(self, spots, lat, lon):
        """The ground around these places alone: [(Ground, the places in it)]."""
        near = {}
        for i in spots:                                    # places in the same tenth of a degree share a piece
            near.setdefault((round(lat[i], 1), round(lon[i], 1)), []).append(i)

        def one(some):
            return ground.Ground(lon[some].min(), lat[some].min(), lon[some].max(), lat[some].max(), stop=self.stop.is_set), some
        out = []
        for q in ground.each(one, near.values(), self.stop.is_set, 6):
            out.append(q)
            self.message = f"Getting the elevation around the best spots, {len(out)} of {len(near)}"
        return out

    def _again(self, lands, lat, lon):
        """{number of a spot: its score toward each target}, worked out on every core."""
        p, folder = self.plan, tempfile.mkdtemp(prefix="hfta-ready-")
        Path(folder, "job.json").write_text(json.dumps({"lib": area.library(), "targets": p["targets"], "height_ft": p["height_ft"], "mhz": p["mhz"]}))
        jobs = []
        for k, (G, some) in enumerate(lands):
            z, x0, y0, px = G.grid()
            np.save(Path(folder, f"z{k}.npy"), z)
            jobs += [({"file": f"z{k}.npy", "x0": x0, "y0": y0, "px": px}, i) for i in some]
        pool = ProcessPoolExecutor(p["cores"], mp_context=multiprocessing.get_context("spawn"), initializer=area._start, initargs=(folder,))
        try:
            out = {}
            for f, i in [(pool.submit(sota._best, folder, ref, float(lat[i]), float(lon[i]), False), i) for ref, i in jobs]:
                if self.stop.is_set():
                    break
                out[i] = f.result()
            return out
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
            shutil.rmtree(folder, ignore_errors=True)
