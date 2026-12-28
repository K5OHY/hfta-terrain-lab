"""SOTA mode: the summits of an area, with only their activation zones run through the engine.

Every zone gets a small grid of its own, much closer together than a whole area could have, on the finest elevation there is. The best
places are then run again at five points 20 m apart, as in area.py. The rest of the land is there to look at in 3D and isn't scored.
"""

import json
import math
import multiprocessing
import shutil
import tempfile
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
from pathlib import Path

import numpy as np

from . import area, engine, ground, parks

MODE = "sota"
DETAIL = {"quick": 100, "normal": 300, "fine": 1000, "ultra": 3000}     # most points in one activation zone
SPACINGS = [5, 7, 10, 15, 20, 30, 45, 60, 90, 120, 180, 250]            # meters between them
MOST = 200                              # summits in one run, the highest first
AROUND_KM = 3.0                         # a summit picked by its number gets the land this far each way
READ_S = (.5, 4)                        # seconds to get the land around one summit: from this computer, from the internet
LEADERS = 2                             # places in a zone run on the original engine


def around(lat, lon, km=AROUND_KM):
    """A square around a summit."""
    y, x = km / 111.32, km / 111.32 / math.cos(math.radians(lat))
    return [[round(lat + a * y, 6), round(lon + b * x, 6)] for a, b in ((-1, -1), (-1, 1), (1, 1), (1, -1))]


def check(ring, band, height_ft, wanted, detail, mhz, found, count, park=None):
    """Everything about a run that is known before it starts. found, count: what parks.summits says about this outline."""
    p = area.check(ring, band, height_ft, wanted, detail, mhz, park)      # the same limits, targets and words for what's wrong
    if not found:
        raise area.AreaError("There are no SOTA summits in this area. Mark a bigger one, or search for a summit.")
    lo, hi = area.speed()
    ways = area.directions(p["targets"])
    times = {}
    for x, most in DETAIL.items():                         # zones are often smaller than the most points allow
        spots = [n * ways / 1000 / p["cores"] for n in (.4 * most * len(found) * lo, most * len(found) * hi)]
        times[x] = {"points": most * len(found), "seconds": [round(10 + len(found) * r + s) for r, s in zip(READ_S, spots)]}
    return {**p, "mode": MODE, "summits": found, "count": count, "times": times, "seconds": times[detail]["seconds"],
            "points": 0, "nx": 0, "ny": 0, "spacing_m": None, "finer": None}


def grid(rings, most):
    """Points on an even grid over a zone: spacing (m), columns, rows, edges, latitudes, longitudes, and which are inside."""
    w, s, e, n = area.bounds(rings)
    k = 111320 * math.cos(math.radians((s + n) / 2))
    size = area.size_km2(rings) * 1e6
    sp = next((x for x in SPACINGS if x * x * most >= size), SPACINGS[-1])
    nx, ny = max(1, round((e - w) * k / sp)), max(1, round((n - s) * 111320 / sp))
    lon, lat = np.meshgrid(w + (np.arange(nx) + .5) / nx * (e - w), n - (np.arange(ny) + .5) / ny * (n - s))
    lat, lon = lat.ravel(), lon.ravel()
    return sp, nx, ny, (w, s, e, n), lat, lon, area.inside(rings, lat, lon)


# ------------------------------------------------------------------ in the worker processes
def _land(folder, z):
    """Read the land around one summit, unless this worker already has it."""
    if area._W.get("zone") != z["file"]:
        area._W.update(zone=z["file"], z=np.load(Path(folder, z["file"]), mmap_mode="r"), x0=z["x0"], y0=z["y0"], px=z["px"])


def _chunk(folder, z, lat, lon):
    _land(folder, z)
    return area._score(lat, lon, area._quick)


def _best(folder, z, lat, lon, original):
    _land(folder, z)
    return area._final(0, lat, lon, area._original if original else area._quick)[1]


# ------------------------------------------------------------------ the job
class Job(area.Job):
    """Like the job for a whole area. Its state has `zones`, one for each summit, in place of `cells`."""

    def __init__(self, plan, name=""):
        super().__init__(plan, name)
        self.message = "Working out the activation zones"
        self.zones = [{k: s[k] for k in ("id", "name", "where", "lat", "lon", "high_m")} for s in plan["summits"]]

    def _prepare(self, k, folder):
        """The zone of one summit, its points and the land around it. Returns what the scoring needs, or None if there's nothing to score."""
        z = self.zones[k]
        if self.stop.is_set():
            return None
        q = parks._zone(z["id"])
        sp, nx, ny, edges, lat, lon, use = grid(q["rings"], DETAIL[self.plan["detail"]])
        G = ground.Ground(*edges, sharp=True)
        r, c = G.index(lat, lon)
        use &= (G.src[r, c] != ground.SEA) & (G.share((area.WATER,), lat, lon, 0) == 0)
        if not use.any():                                  # a zone narrower than the spacing still has its top
            use[np.argmin((lat - q["top"][0]) ** 2 + (lon - q["top"][1]) ** 2)] = True
        a, x0, y0, px = G.grid()
        file = f"z{k}.npy"
        np.save(Path(folder, file), a)
        trees = G.share(area.TREES, lat, lon, 500) if G.cover_ok else np.ones(len(lat))
        fine = G.fine is not None and bool(G.sharp[r * ground.SHARP + 1, c * ground.SHARP + 1][use].all())
        with self.lock:
            z.update(rings=q["rings"], top=q["top"], bare=q["bare"], spacing_m=sp, nx=nx, ny=ny, bounds=edges, points=int(use.sum()))
            z["score"] = np.full(nx * ny, np.nan)
        return {"k": k, "file": file, "x0": x0, "y0": y0, "px": px, "lat": lat, "lon": lon, "todo": np.flatnonzero(use), "fine": fine,
                "source": [ground.ORDER[i] for i in np.minimum(G.src[r, c], len(ground.ORDER) - 1)], "trees": trees,
                "ft": G.at(lat, lon) * engine.FT_PER_M, "each": np.full((len(self.plan["targets"]), nx * ny), np.nan, np.float32),
                "failed": G.failed, "cover": G.cover_ok, "size": a.size}

    def _spot(self, q, i, v):
        T, src = self.plan["targets"], q["source"][i]
        return {"lat": round(float(q["lat"][i]), 6), "lon": round(float(q["lon"][i]), 6), "db": round(sum(v) / len(T), 1),
                "each": {t["id"]: round(x, 1) for t, x in zip(T, v)}, "ground_ft": round(float(q["ft"][i])), "source": src,
                "off_db": area.error_db(ground.SOURCES[src]["kind"], float(q["trees"][i]), len(T) < 3)}

    def _wait(self, waiting):
        return wait(waiting, timeout=.5, return_when=FIRST_COMPLETED)

    def _work(self):
        p, T = self.plan, self.plan["targets"]
        folder, pool = tempfile.mkdtemp(prefix="hfta-sota-"), None
        try:
            land, why = [], None
            with ThreadPoolExecutor(4) as readers:
                waiting = {readers.submit(self._prepare, k, folder): k for k in range(len(self.zones))}
                done = 0
                while waiting:
                    for f in self._wait(set(waiting))[0]:
                        k = waiting.pop(f)
                        try:
                            q = f.result()
                            if q:
                                land.append(q)
                        except (parks.NoPark, ground.NotReached) as e:       # the others are still worth having
                            self.zones[k]["failed"], why = True, e
                        done += 1
                        self.message = f"Working out the activation zones, {done} of {len(self.zones)}"
            if self.stop.is_set():
                return
            if not land:
                raise area.AreaError(str(why))
            p["points"] = sum(len(q["todo"]) for q in land)
            self.message = "Scoring the activation zones"
            Path(folder, "job.json").write_text(json.dumps({"lib": area.library(), "targets": T, "height_ft": p["height_ft"], "mhz": p["mhz"]}))
            pool = ProcessPoolExecutor(min(p["cores"], max(1, p["points"] // 40)), mp_context=multiprocessing.get_context("spawn"), initializer=area._start, initargs=(folder,))
            ref = lambda q: {k: q[k] for k in ("file", "x0", "y0", "px")}
            jobs = {}
            for q in land:
                for i in range(0, len(q["todo"]), area.CHUNK):
                    part = q["todo"][i:i + area.CHUNK]
                    jobs[pool.submit(_chunk, folder, ref(q), q["lat"][part], q["lon"][part])] = q, part
            while jobs and not self.stop.is_set():
                for f in self._wait(set(jobs))[0]:
                    q, part = jobs.pop(f)
                    v = f.result()
                    q["each"][:, part] = v
                    with self.lock:
                        self.zones[q["k"]]["score"][part] = v.mean(0)
                        self.done += len(part)
            if self.stop.is_set():
                return
            self.message = "Checking the best spots on the original engine"
            for q in land:                                 # the best on average, then the best toward each target
                z = self.zones[q["k"]]
                apart = max(20.0, 1.5 * z["spacing_m"])
                tops = area.pick(z["score"], q["lat"], q["lon"], LEADERS, apart, 1)
                more = {i for e in q["each"] for i in area.pick(e, q["lat"], q["lon"], 1, apart, 1)} - set(tops) if len(T) > 1 else set()
                for i in (*tops, *sorted(more)):
                    jobs[pool.submit(_best, folder, ref(q), float(q["lat"][i]), float(q["lon"][i]), i in tops)] = q, i
            self.result["checked"] = sum(min(LEADERS, z["points"]) for z in self.zones if "points" in z)
            got = {q["k"]: [] for q in land}
            while jobs and not self.stop.is_set():
                for f in self._wait(set(jobs))[0]:
                    q, i = jobs.pop(f)
                    got[q["k"]].append(self._spot(q, i, f.result()))
            if self.stop.is_set():
                return
        finally:
            if pool:
                pool.shutdown(wait=True, cancel_futures=True)
            shutil.rmtree(folder, ignore_errors=True)
        with self.lock:
            for q in land:
                z = self.zones[q["k"]]
                z["got"] = sorted(got[q["k"]], key=lambda s: -s["db"])
                z["each"] = {t["id"]: [None if math.isnan(x) else round(float(x) * 10) for x in e] for t, e in zip(T, q["each"])}
            self._facts(land)

    def _facts(self, land):
        """Where the elevation came from, and how far off that could make the scores."""
        T, n = self.plan["targets"], self.plan["points"]
        used = [(q["source"][i], float(q["trees"][i])) for q in land for i in q["todo"]]
        ids = [k for k in ground.ORDER if any(s == k for s, _ in used)]
        self.result.update(
            sources=[{"id": k, **ground.SOURCES[k], "share": round(sum(s == k for s, _ in used) / n, 3)} for k in ids],
            skipped={ground.SOURCES[k]["name"]: v for q in land for k, v in q["failed"].items()},
            cover=all(q["cover"] for q in land), sharp=round(sum(len(q["todo"]) for q in land if q["fine"]) / n, 3),
            ground={"points": sum(q["size"] for q in land), "apart_m": round(111320 / land[0]["px"])},
            best=sorted((self.zones[q["k"]]["got"][0] for q in land), key=lambda s: -s["db"])[:area.SHOWN], worst=[])
        for kind in area.OFF:
            at = [t for s, t in used if ground.SOURCES[s]["kind"] == kind]
            if at:
                self.result["warning"] = {"kind": kind, "share": round(len(at) / n, 3), "trees": round(float(np.mean(at)), 2) if self.result["cover"] else None,
                                          "off_db": round(float(np.percentile([area.error_db(kind, t, len(T) < 3) for t in at], 90)), 1)}
                break

    def state(self, cells=True):
        out = super().state(False)
        with self.lock:
            out.update(mode=MODE, count=self.plan["count"], zones=[])
            for z in self.zones:
                q = {k: v for k, v in z.items() if k != "score"}
                if cells and "score" in z:                 # tenths of a dB, null where nothing is scored
                    q["cells"] = [None if math.isnan(v) else round(v * 10) for v in z["score"].tolist()]
                out["zones"].append(q)
        return out
