"""Finer scores for the part of a finished area that the page is zoomed in on. They are kept beside the area.

A level of 2, 4, 8, 16 or 32 cuts every square of the area's own grid into that many a side. The finer squares come in tiles of
SIDE by SIDE, counted from the north-west.
"""
import atexit
import json
import math
import multiprocessing
import shutil
import sqlite3
import tempfile
import threading
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import area, ground

LEVELS = (2, 4, 8, 16, 32)
SIDE = 8                                # small, so that the first ones are ready within seconds
FINEST_M = 10.0                         # meters: the elevation has no more to say below this
MOST = 1000                             # tiles asked for at once
PIECE = .05                             # degrees: the elevation is read in squares of this size, with the land around that the engine looks at
READERS = 3                             # pieces read at the same time
IDLE = 90                               # seconds without a question before the workers go home
_lock = threading.RLock()
_crew = None


def _open(key):
    """The file with an area's finer scores. A closed one can be deleted, also on Windows, so nobody keeps it open."""
    db = sqlite3.connect(area._file(key).with_suffix(".fine"), timeout=10)
    db.execute("drop table if exists tiles")               # 0.9.10 kept bigger ones
    db.execute("create table if not exists small (level int, i int, j int, scores blob, primary key (level, i, j))")
    return db


def _kept(key, level, tiles):
    if not area._file(key).with_suffix(".fine").exists():
        return {}
    db = _open(key)
    try:
        rows = ((t, db.execute("select scores from small where level = ? and i = ? and j = ?", (level, *t)).fetchone()) for t in tiles)
        return {t: r[0] for t, r in rows if r}
    finally:
        db.close()


def _keep(key, level, tile, scores):
    if not area._file(key).exists():                       # deleted by now
        return
    db = _open(key)
    try:
        with db:
            db.execute("insert or replace into small values (?, ?, ?, ?)", (level, *tile, scores))
    finally:
        db.close()


def points(d, level, i, j):
    """Latitudes and longitudes of a tile's squares, row by row from the north-west, and which of them are on the grid."""
    w, s, e, n = d["bounds"]
    nx, ny = d["nx"] * level, d["ny"] * level
    c, r = np.meshgrid(i * SIDE + np.arange(SIDE), j * SIDE + np.arange(SIDE))
    return n - (r.ravel() + .5) / ny * (n - s), w + (c.ravel() + .5) / nx * (e - w), ((c < nx) & (r < ny)).ravel()


def _tile(path, grid, lat, lon):
    """In a worker: the scores of one tile, on the piece of land in that file."""
    if area._W.get("path") != path:
        area._W.update(path=path, z=np.load(path, mmap_mode="r"), **grid)
    return area._score(lat, lon, area._quick)


class Crew:
    """The workers for one area. The elevation is read in the background, a piece at a time, so a question never waits for it."""

    def __init__(self, d, T):
        self.d, self.T, self.key = d, T, d["id"]
        self.error = None
        self.jobs, self.wanted, self.gone = {}, (0, []), False
        self.land, self.asked = {}, set()                  # the pieces that are ready, and the ones being read
        self.folder = tempfile.mkdtemp(prefix="hfta-fine-")
        self.timer = None
        Path(self.folder, "job.json").write_text(json.dumps({"lib": area.library(), "targets": T, "height_ft": d["height_ft"], "mhz": d["mhz"]}))
        self.readers = ThreadPoolExecutor(READERS)
        self.pool = ProcessPoolExecutor(max(1, area.workers() - 1), mp_context=multiprocessing.get_context("spawn"),
                                        initializer=area._start, initargs=(self.folder,))
        self.pool.submit(int)                              # starts the workers, also when there is nothing to do yet

    def _piece(self, level, t):
        """The piece of land with this tile's middle: row and column of a grid over the world."""
        (w, s, e, n), d = self.d["bounds"], self.d
        lat, lon = n - (t[1] + .5) * SIDE / (d["ny"] * level) * (n - s), w + (t[0] + .5) * SIDE / (d["nx"] * level) * (e - w)
        return math.floor(lat / PIECE), math.floor(lon / PIECE)

    def _read(self, p):
        try:
            if self.gone or p not in self.asked:
                return
            d, (w, s, e, n) = self.d, self.d["bounds"]
            x, y = (SIDE / 4 * (hi - lo) / d[k] for lo, hi, k in ((w, e, "nx"), (s, n, "ny")))      # half of the widest tile sticks out
            G = ground.Ground(p[1] * PIECE - x, p[0] * PIECE - y, (p[1] + 1) * PIECE + x, (p[0] + 1) * PIECE + y, sharp=bool(d.get("sharp")))
            z, x0, y0, px = G.grid()
            path = str(Path(self.folder, f"{p[0]}_{p[1]}.npy"))
            np.save(path, z)
            G.fine = G.sharp = None                        # the workers have it; here only the kind of ground is used
            with _lock:
                self.land[p] = G, path, {"x0": x0, "y0": y0, "px": px}
                self.asked.discard(p)
                if not self.gone:
                    self.want(*self.wanted)
        except Exception as e:                             # the page says so, and the map stays as it was
            if not self.gone:
                self.error = str(e) if isinstance(e, ground.NotReached) else f"{type(e).__name__}: {str(e)[:200]}"
        finally:
            if self.gone:
                shutil.rmtree(self.folder, ignore_errors=True)

    def want(self, level, tiles):
        """Work on these tiles, the first ones first, and on nothing else."""
        self.wanted = level, tiles
        ask, need = {(level, *t) for t in tiles}, {}
        for k, f in list(self.jobs.items()):
            if k not in ask:
                f.cancel()                                 # done() takes it off the list; one that has begun is finished and kept
        for t in tiles:
            if (level, *t) in self.jobs:
                continue
            p = self._piece(level, t)
            if p in self.land:
                self._begin(level, t, *self.land[p])
            else:
                need[p] = 1
        self.asked &= set(need)
        for p in need:
            if p not in self.asked:
                self.asked.add(p)
                self.readers.submit(self._read, p)

    def _begin(self, level, t, G, path, grid):
        lat, lon, on = points(self.d, level, *t)
        use = on.copy()
        use[on] = area.inside(self.d["ring"], lat[on], lon[on])
        if self.d.get("parts"):                            # a 3D map with scores in some of it
            use &= np.any([(lon >= w) & (lon <= e) & (lat >= s) & (lat <= n) for w, s, e, n in self.d["parts"]], 0)
        if use.any():
            r, c = G.index(lat[use], lon[use])
            use[use] = (G.src[r, c] != ground.SEA) & (G.cover[r, c] != area.WATER)
        if not use.any():
            _keep(self.key, level, t, np.full((len(self.T), SIDE * SIDE), area.NONE, np.int8).tobytes())
            return

        def done(f):
            if not f.cancelled() and not f.exception():
                out = np.full((len(self.T), SIDE * SIDE), area.NONE, np.int8)
                out[:, use] = np.clip(f.result() * 10, -127, 127).round()
                _keep(self.key, level, t, out.tobytes())
            elif not f.cancelled():
                self.error = "The finer scores stopped."
            with _lock:
                self.jobs.pop((level, *t), None)
        f = self.jobs[(level, *t)] = self.pool.submit(_tile, path, grid, lat[use], lon[use])
        f.add_done_callback(done)

    def rest(self):
        """Stay a little longer: the next look is often close by."""
        if self.timer:
            self.timer.cancel()
        self.timer = threading.Timer(IDLE, lambda: stop(self))
        self.timer.daemon = True
        self.timer.start()

    def close(self):
        self.gone = True
        if self.timer:
            self.timer.cancel()
        self.readers.shutdown(wait=False, cancel_futures=True)
        self.pool.shutdown(wait=False, cancel_futures=True)
        shutil.rmtree(self.folder, ignore_errors=True)


def stop(only=None):
    """Send the workers home, because the area is deleted, another one is being scored, or nobody has asked for a while."""
    global _crew
    with _lock:
        if _crew and only in (None, _crew):
            _crew.close()
            _crew = None


atexit.register(stop)


def look(d, level, tiles, soon=False):
    """The finer scores of these tiles that are ready: {(i, j): bytes, target by target like area.toward()}, and how many are still
    being worked on. The first ones are done first. No tiles: stop working.
    soon: someone may zoom in shortly, so get the elevation and the workers ready."""
    global _crew
    if d["mode"] != "full" or not d["targets"]:
        raise area.AreaError("This map has no scores to sharpen.")
    if level not in LEVELS or d["spacing_m"] / level < FINEST_M or len(tiles) > MOST:
        raise area.AreaError("That's finer than the elevation.")
    wide, high = (-(-d[k] * level // SIDE) for k in ("nx", "ny"))
    tiles = [t for t in dict.fromkeys(tiles) if 0 <= t[0] < wide and 0 <= t[1] < high]
    ready = _kept(d["id"], level, tiles)
    todo = [t for t in tiles if t not in ready]
    with _lock:
        if _crew and _crew.key != d["id"]:
            stop()
        if _crew and _crew.error:
            why = _crew.error
            stop()
            raise area.AreaError(why)
        if (todo or soon) and not _crew:
            w, s, e, n = d["bounds"]
            ids = [t["id"] for t in d["targets"]]
            T, _ = area.targets((s + n) / 2, (w + e) / 2, d["band"], ids)
            if [t["id"] for t in T] != ids:
                raise area.AreaError("This area was made with an older version. Run it again to sharpen it.")
            _crew = Crew(d, T)
        if _crew and not soon:
            _crew.want(level, todo)
        if _crew:
            _crew.rest()
    return ready, len(todo)
