"""Make terrain_lab/data/verticals.json from Antenna Bench's NEC-2 results (https://github.com/K5OHY/antenna-bench).

    python tools/antennas/verticals.py path/to/antenna-bench/classic.json

A quarter-wave vertical over level ground: gain (dBi) at 0, 2 ... 90 degrees for each band, soil, base height and number of
radials. With few radials the pattern differs by up to about 0.3 dB around the compass; the cut kept is the one Antenna Bench shows."""

import json
import sys
from pathlib import Path

src = json.loads(Path(sys.argv[1]).read_text())["vertical"]
opts = {o["k"]: o["vals"] for o in src["opts"]}
bands = list(next(iter(src["geos"].values()))["b"])
out = {"source": "https://github.com/K5OHY/antenna-bench", "step_deg": 2, "bases_ft": opts["base"], "radials": opts["nrad"], "gain": {
    b: {s: {str(h): {str(n): src["geos"][f"{h}|{s}|{n}"]["b"][b]["elA"] for n in opts["nrad"]} for h in opts["base"]}
        for s in opts["gnd"]} for b in bands}}
dst = Path(__file__).resolve().parents[2] / "terrain_lab" / "data" / "verticals.json"
dst.write_text(json.dumps(out, separators=(",", ":")) + "\n")
print(dst, dst.stat().st_size)
