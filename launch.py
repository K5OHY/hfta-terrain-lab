"""Start the local app if necessary, then open it in the default browser."""
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
URL = "http://127.0.0.1:8502"


def ready():
    try:
        with urllib.request.urlopen(URL + "/api/options", timeout=1) as response:
            return "antennas" in json.load(response)
    except Exception:
        return False


def rotate(path, limit=1_000_000):
    """Keep a log under about 1 MB: move it to name.1 (replacing the old one)."""
    try:
        if path.exists() and path.stat().st_size > limit:
            path.replace(path.with_name(path.name + ".1"))
    except OSError:
        pass  # a log in use or locked shouldn't stop the app from starting


if not ready():
    for name in ("server.log", "server-error.log"):
        rotate(ROOT / name)
    with (ROOT / "server.log").open("a", encoding="utf-8") as log:
        process = subprocess.Popen([sys.executable, str(ROOT / "server.py")], cwd=ROOT,
                                   stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(40):
        if ready():
            break
        if process.poll() is not None:
            raise SystemExit("HFTA could not start. See server.log in this folder.")
        time.sleep(0.25)
if not ready():
    raise SystemExit("HFTA did not become ready. See server.log in this folder.")
with urllib.request.urlopen(URL + "/api/options", timeout=10) as response:
    area = json.load(response).get("area")
webbrowser.open(URL + "/area" if area else URL)            # the 3D maps, where they could be set up
