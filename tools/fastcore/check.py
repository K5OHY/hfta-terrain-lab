"""The faster core must return exactly the stock core's bits.

Runs both libraries on the same inputs and compares every output bit for bit
(NaNs included). Exits 1 on any difference; the Docker build runs this, so an image
whose fast core differs from the stock one is never deployed. Standard library only.

Usage: python tools/fastcore/check.py STOCK_LIB FAST_LIB PRO_DIR [EVERY]
EVERY = n uses each nth profile in PRO_DIR (upstream has about 80); the default is all.
"""
import ctypes
import math
import multiprocessing
import random
import sys
from pathlib import Path

F, I = ctypes.c_float, ctypes.c_int16
FREQS = [1.83, 3.65, 5.36, 7.1, 10.1, 14.2, 18.1, 21.2, 24.9, 28.4]
ANTENNAS = [(1, [33], [1]), (1, [70], [1]), (3, [70], [1]), (5, [100], [1]), (7, [120], [1]), (2, [15], [1]),
            (4, [60, 30], [1, -1]), (4, [90, 60, 30], [1, 1, -1]), (6, [120, 90, 60, 30], [1, 1, 1, 1])]
SOILS = [(13.0, 0.005), (5.0, 0.001), (80.0, 5.0)]


def profiles(pro_dir, every=1):
    """(name, feet, feet): upstream's real profiles, then made-up ground from flat to mountains."""
    for p in sorted(Path(pro_dir).glob("*.[pP][rR][oO]"))[::every]:
        fac, rows = 1.0, []
        for ln in p.read_text(errors="replace").splitlines():
            if ln.strip().lower().startswith("meters"):
                fac = 3.28084
            try:
                a, b = (float(x) for x in ln.replace(",", " ").split()[:2])
            except ValueError:
                continue
            rows.append((a * fac, b * fac))
        yield p.name, [r[0] for r in rows[:147]], [r[1] for r in rows[:147]]
    d = [i * 98.4252 for i in range(147)]
    yield "flat", d, [1000.0] * 147
    yield "slope down", d, [3000.0 - 0.12 * x for x in d]
    yield "two ridges", d, [1000 + 300 * math.exp(-((x - 4000) / 600) ** 2) + 500 * math.exp(-((x - 9000) / 900) ** 2) for x in d]
    rng = random.Random(20261223)
    for rough in (1, 3, 8, 20):
        h, hs = 1500.0, []
        for _ in d:
            hs.append(h)
            h += rng.gauss(0, rough)
        yield f"random {rough} ft/step", d, hs


def load(path):
    f = ctypes.CDLL(str(Path(path).resolve())).ytwcore1_
    f.restype = None
    return f


def run(f, d, h, freq, typ, heights, phases, soil, nodiff):
    dg, hg = (F * 151)(0, *d), (F * 151)(0, *h)
    ant, ph, out = (F * 4)(*heights), (I * 4)(*(phases + [1] * (4 - len(phases)))), (F * 140)()
    f(dg, hg, ant, ctypes.byref(F(freq)), ctypes.byref(F(soil[0])), ctypes.byref(F(soil[1])), ctypes.byref(I(typ)),
      ctypes.byref(I(nodiff)), ctypes.byref(I(0)), ctypes.byref(F(0.0)), out, ph)
    return bytes(out)


def check_profile(job):
    """Compare both cores on one profile with every antenna; (cases, descriptions of any that differ)."""
    stock_lib, fast_lib, i, (name, d, h) = job
    stock, fast = load(stock_lib), load(fast_lib)
    cases, bad = 0, []
    for j, (typ, heights, phases) in enumerate(ANTENNAS):
        for n in range(3):   # rotate through bands and soils so every pairing turns up across profiles
            freq, soil = FREQS[(i + 3 * j + 4 * n) % len(FREQS)], SOILS[(i + n) % 3]
            args = (d, h, freq, typ, heights, phases, soil, int((i + j + n) % 9 == 0))
            cases += 1
            if run(stock, *args) != run(fast, *args):
                bad.append(f"{name}, {freq} MHz, type {typ}, {heights} ft")
    return cases, bad


def main():
    stock, fast, pro_dir = sys.argv[1:4]
    every = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    jobs = [(stock, fast, i, p) for i, p in enumerate(profiles(pro_dir, every))]
    with multiprocessing.Pool() as pool:
        results = pool.map(check_profile, jobs, chunksize=1)
    cases, bad = sum(c for c, _ in results), [b for _, bs in results for b in bs]
    for b in bad:
        print(f"DIFFERS: {b}")
    print(f"{len(jobs)} profiles, {cases} cases, {cases * 140} values: "
          + (f"{len(bad)} cases differ" if bad else "all identical"))
    return 1 if bad or not cases else 0


if __name__ == "__main__":
    sys.exit(main())
