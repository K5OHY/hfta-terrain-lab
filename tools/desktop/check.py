"""Try a running copy the way a person would: one spot, then a small area, then a click and the 3D heights.

Usage: python tools/desktop/check.py COMMAND [ARGS...]      starts the command, checks it, stops it. Needs the internet.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

U = "http://127.0.0.1:8512"


def call(path, body=None, raw=False):
    r = urllib.request.Request(U + path, json.dumps(body).encode() if body else None, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=120) as f:
            return f.read() if raw else json.load(f)
    except urllib.error.HTTPError as e:                    # say why, not only the number
        sys.exit(f"{path}: {e.code} {e.read()[:300]}")


t0 = time.time()
app = subprocess.Popen(sys.argv[1:], env={**os.environ, "PORT": "8512", "HFTA_NO_BROWSER": "1"})
try:
    while True:
        try:
            o = call("/api/options")
            break
        except OSError:
            if app.poll() is not None or time.time() - t0 > 120:
                sys.exit("it didn't start")
            time.sleep(.5)
    print(f"started in {time.time() - t0:.1f} s, area page: {o['area']}")
    assert o["area"]
    one = call("/api/analyze", {"lat": 31.85, "lon": -104.85, "brg": 45, "ant": "dipole", "band": "20m", "h_ft": 30})
    print("one spot:", one["provenance"]["terrain"]["source"], one["aoa"]["fom_delta_db"], one["provenance"]["engine"]["library"])
    s, w = 31.84, -104.88
    key = call("/api/area", {"ring": [[s, w], [s + .02, w], [s + .02, w + .02], [s, w + .02]], "band": "20m", "height_ft": 30,
                             "regions": ["EU", "JA", "OC"], "detail": "quick"})["id"]
    while (d := call(f"/api/area/{key}"))["status"] == "running" and time.time() - t0 < 600:
        time.sleep(1)
    print(d["status"], d["error"] or "", d["points"], "spots in", d["seconds"], "s on", d["cores"], "cores;", [x["id"] for x in d.get("sources", [])])
    assert d["status"] == "done"
    print("spread", d["spread"], "best", [(b["db"], b["each"]) for b in d["best"][:3]])
    b = d["best"][0]
    print("click", call(f"/api/area/{key}/spot?lat={b['lat']}&lon={b['lon']}")["each"])
    print("3D heights:", len(call(f"/api/area/{key}/heights", raw=True)) // 4, "points")
    if d["spacing_m"] >= 20:                               # finer scores for a corner of it, as when zoomed in
        while (q := call(f"/api/area/{key}/sharpen", {"level": 2, "tiles": [[0, 0], [1, 0]]}))["left"] and time.time() - t0 < 600:
            time.sleep(1)
        print("sharpened", len(q["tiles"]), "tiles")
        assert len(q["tiles"]) == 2
finally:
    app.terminate()
    try:
        app.wait(15)
    except subprocess.TimeoutExpired:
        app.kill()
