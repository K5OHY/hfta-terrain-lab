"""Is there a newer desktop app? Only the copies people download ask; the website and copies made with git don't."""
import os
import re
import shlex
import sys
import threading
import time
from pathlib import Path, PurePosixPath

import requests

from .places import HEADERS

REPO = "K5OHY/hfta-terrain-lab"
FOLDER = "HF-Terrain-Lab"
OLD_MAC = "The Mac download here is still an earlier version"     # desktop.yml says so in a release until the new Mac copy is in
AGAIN = 6 * 3600                                                  # seconds between two questions to GitHub
_lock, _last = threading.Lock(), {}


def version():
    """The published version this copy is, like "0.9.9", or "" for any other copy. tools/desktop/build.sh writes the file."""
    v = os.environ.get("HFTA_VERSION")                            # to try the notice out
    if v is None:
        try:
            v = (Path(__file__).parent / "data" / "version.txt").read_text(encoding="utf-8")
        except OSError:
            return ""
    return v.strip().removeprefix("v")


def _parts(v):
    return tuple(int(n) for n in v.split(".")) if re.fullmatch(r"\d+(\.\d+)*", v) else ()


def system():
    return {"win32": "Windows", "darwin": "Mac"}.get(sys.platform, "Linux")


def newest(kind):
    """The newest version there is for this kind of computer, or "" while its copy isn't up yet."""
    if time.time() - _last.get("at", -AGAIN) > AGAIN:
        _last["at"] = time.time()                                 # no connection: just as quiet until the next time
        r = requests.get(f"https://api.github.com/repos/{REPO}/releases/latest", headers=HEADERS, timeout=8)
        r.raise_for_status()
        _last["release"] = r.json()
    d = _last.get("release") or {}
    file = f"{FOLDER}-{kind}." + ("zip" if kind == "Windows" else "tar.gz")
    if not any(a["name"] == file for a in d.get("assets", [])) or kind == "Mac" and OLD_MAC in (d.get("body") or ""):
        return ""
    return d["tag_name"].removeprefix("v")


def command(kind, program):
    """The line that swaps the app for the newest one. The old copy only goes once the new one has arrived."""
    at = PurePosixPath(program).parent                            # a Mac or Linux path, wherever this runs
    place = shlex.quote(str(at.parent)) if at.name == FOLDER else "~"
    file = f"{FOLDER}-{kind}.tar.gz"
    return (f"cd {place} && curl -fLO https://github.com/{REPO}/releases/latest/download/{file} && rm -rf {FOLDER} && "
            f"tar xzf {file} && rm {file} && ./{FOLDER}/{FOLDER}")


def check():
    """{"have", "new", "system", ...} with how to get it, or None if this copy is the newest or it can't be told."""
    have, kind = version(), system()
    if not _parts(have):
        return None
    try:
        with _lock:
            new = newest(kind)
    except (requests.RequestException, ValueError, KeyError):
        return None
    if _parts(new) <= _parts(have):
        return None
    how = ({"download": f"https://github.com/{REPO}/releases/latest/download/{FOLDER}-Windows.zip", "folder": str(Path(sys.executable).parent)}
           if kind == "Windows" else {"command": command(kind, sys.executable)})
    return {"have": have, "new": new, "system": kind, **how}
