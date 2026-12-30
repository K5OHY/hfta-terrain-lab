"""Scores for a part of a finished 3D map: the land around one spot, on the same map. More parts can be added later.

The map becomes one like those scored whole, with a grid over all of it that has scores only in its parts (`parts`, a box each).
So clicking, sharpening, the lists of spots and the choice of a target all work as they do there.
"""
import math

import numpy as np

from . import area, sharpen

MILES = (.5, 1, 2)                      # how far to score each way from the spot
SPACINGS = (30, 60, 90, 120, 180, 250, 400)     # meters between spots; zooming in sharpens them
SMALL_KM2 = 60                          # a map up to this big gets the closest spots
MAX_CELLS = 300_000                     # squares in the grid over the whole map


def box(lat, lon, miles):
    y = miles * 1609.344 / 111320
    x = y / math.cos(math.radians(lat))
    return [round(v, 6) for v in (lon - x, lat - y, lon + x, lat + y)]


def _in(b, lat, lon):
    return (lon >= b[0]) & (lon <= b[2]) & (lat >= b[1]) & (lat <= b[3])


def check(d, lat, lon, band, height_ft, wanted, mhz, zone=None):
    """What a run around this spot would be, for each size: {miles: plan}. A map that has scores keeps its antenna and targets.

    zone: the west, south, east and north ends of a summit's activation zone, for one more size called "zone"."""
    if d["mode"] != "map" and not d.get("parts"):
        raise area.AreaError("This map has its scores already.")
    w, s, e, n = d["bounds"]
    if not area.inside(d["ring"], np.array([lat]), np.array([lon]))[0]:
        raise area.AreaError("That spot is outside this map.")
    k = 111320 * math.cos(math.radians((s + n) / 2))
    wide, high = (e - w) * k, (n - s) * 111320
    if d.get("parts"):
        sp, nx, ny = d["spacing_m"], d["nx"], d["ny"]
        band, height_ft, mhz, wanted = d["band"], d["height_ft"], d["mhz"], [t["id"] for t in d["targets"]]
    else:
        size = lambda sp: (max(1, round(wide / sp)), max(1, round(high / sp)))
        sp = next(x for x in SPACINGS if x == SPACINGS[-1] or (x > SPACINGS[0] or d["km2"] <= SMALL_KM2) and math.prod(size(x)) <= MAX_CELLS)
        nx, ny = size(sp)
    T, missing = area.targets((s + n) / 2, (w + e) / 2, band, wanted)
    if not T:
        raise area.AreaError("There's no signal data from here to the places you picked on this band. Pick another band.")
    if d.get("parts") and [t["id"] for t in T] != wanted:
        raise area.AreaError("This map was made with an older version, so it can't be added to. Make the map again.")
    la, lo = area.places_on(d["bounds"], nx, ny)
    free = area.inside(d["ring"], la, lo)
    if d.get("cells"):
        free &= np.array([c is None for c in d["cells"]])
    ms, cores, out = area.speed(), area.workers(), {}
    sizes = {m: box(lat, lon, m) for m in MILES}
    if zone:                                               # and a little around it, so that a small top gets a few squares of the grid
        y = max(60, sp) / 111320
        x = y / math.cos(math.radians(lat))
        sizes["zone"] = [round(v, 6) for v in (zone[0] - x, zone[1] - y, zone[2] + x, zone[3] + y)]
    for m, b in sizes.items():
        use = free & _in(b, la, lo)
        count = int(use.sum())
        out[m] = {**{x: d[x] for x in ("ring", "park", "km2")}, "mode": "full", "part": b, "use": use, "points": count, "spacing_m": sp, "nx": nx, "ny": ny,
                  "targets": T, "missing": missing, "cores": cores, "band": band, "mhz": mhz, "height_ft": height_ft, "detail": "quick", "sharp": bool(d.get("sharp")),
                  "seconds": [round(5 + count * area.directions(T) * v / 1000 / cores) for v in ms]}
    return out


class Job(area.Job):
    """Scores one part and puts it with what the map has. The saved map is only replaced when it's done."""

    def __init__(self, plan, old):
        super().__init__(plan, old["name"])
        self.id, self.old, self.whole = old["id"], old, False

    def _work(self):
        if not self.plan["points"]:
            raise area.AreaError("This land has its scores already.")
        super()._work()
        if self.stop.is_set():
            return
        old, T = self.old, self.plan["targets"]
        with self.lock:
            new = self.result
            if old.get("parts"):
                before = np.frombuffer(area.toward(self.id), np.int8).reshape(self.each.shape)
                self.each = np.where(before != area.NONE, before, self.each)
                had = np.array([np.nan if c is None else c / 10 for c in old["cells"]])
                self.score = np.where(np.isnan(had), self.score, had)
                apart = max(60.0, 2.5 * self.plan["spacing_m"])

                def both(a, b, most, value, sign):
                    out = []
                    for q in sorted(a + b, key=lambda q: -sign * value(q)):
                        if len(out) < most and all(math.hypot((q["lat"] - p["lat"]) * 111320, (q["lon"] - p["lon"]) * 111320 * math.cos(math.radians(p["lat"]))) >= apart for p in out):
                            out.append(q)
                    return out
                ends = lambda a, b, value: {"best": both(a["best"], b["best"], area.SHOWN, value, 1), "worst": both(a["worst"], b["worst"], area.ENDED, value, -1)}
                new.update(ends(old, new, lambda q: q["db"]))
                new["by"] = {t["id"]: ends(old["by"][t["id"]], new["by"][t["id"]], lambda q, k=t["id"]: q["each"][k]) for t in T} if new.get("by") else {}
                new["checked"] += old.get("checked", 0)
                new["ground"] = {**new["ground"], "points": new["ground"]["points"] + old["ground"]["points"]}
                if (old.get("warning") or {}).get("off_db", -1) > (new.get("warning") or {}).get("off_db", -1):
                    new["warning"] = old["warning"]
            v = self.score[~np.isnan(self.score)]
            new["spread"] = {k: round(float(np.percentile(v, p)), 1) for k, p in (("low", 5), ("middle", 50), ("high", 95))}
            new["parts"] = [*old.get("parts", []), self.plan["part"]]
            new.update({k: old[k] for k in ("sources", "sharp", "ground_ft") if k in old})      # of the whole map
        sharpen.stop()
        area._file(self.id).with_suffix(".fine").unlink(missing_ok=True)      # it says "no score" where there is one now
        self.whole = True

    def state(self, cells=True):
        out = super().state(cells)
        if self.whole:                                     # what the map has in all
            out["made"] = self.old["made"]
            if self.old.get("parts"):
                out["points"] += self.old["points"]
                out["seconds"] = round(out["seconds"] + self.old["seconds"], 1)
                out["work"] = area.work(out["points"], area.directions(self.plan["targets"]))
        return out
