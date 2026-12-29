"""HF Terrain Lab as a program of its own: starts the app on this computer and opens it in the browser.

tools/desktop/build.sh packs this with Python and the engines, so the person needs nothing else installed.
"""
import json
import multiprocessing
import os
import sys
import threading
import time
import urllib.request
import webbrowser

PORT = int(os.environ.get("PORT", "8502"))
URL = f"http://localhost:{PORT}"


def running():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/options", timeout=1) as r:
            return "antennas" in json.load(r)
    except Exception:
        return False


def show_when_ready():
    for _ in range(240):
        if running():
            print(f"\nHF Terrain Lab is running at {URL}\nLeave this window open while you use it. Close it to stop.\n", flush=True)
            if not os.environ.get("HFTA_NO_BROWSER"):
                webbrowser.open(URL + "/area")
            return
        time.sleep(.25)
    print("HF Terrain Lab didn't start. Close this window and try again.", flush=True)


def main():
    if running():                                          # a second double-click just opens the page again
        webbrowser.open(URL + "/area")
        return
    print("Starting HF Terrain Lab…", flush=True)
    threading.Thread(target=show_when_ready, daemon=True).start()
    import uvicorn

    import server
    uvicorn.run(server.app, host="127.0.0.1", port=PORT, log_level="warning", timeout_graceful_shutdown=2)
    server.leave()


if __name__ == "__main__":
    multiprocessing.freeze_support()                       # the area page's helpers start this same program again
    for out in (sys.stdout, sys.stderr):
        if out and hasattr(out, "reconfigure"):
            out.reconfigure(encoding="utf-8", errors="replace")
    main()
