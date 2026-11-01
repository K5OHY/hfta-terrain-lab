import json
from pathlib import Path
import sys
import numpy as np
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import analysis, engine, terrain
rows = []
for brg in [38, 152]:
    for step in [30.0, 4400 / 147]:
        d, h, src = terrain.profile_with_source(32.23338, -101.48916, brg, 4400, step)
        for height in [34, 35, 36]:
            g = engine.pattern(d*engine.FT_PER_M, h*engine.FT_PER_M, [height], [1], 14.2, "Dipole", "Average", True)
            k = int(np.argmax(g[:138]))
            rows.append({"bearing":brg,"step_m":step,"end_m":float(d[-1]),"height_ft":height,
                         "peak_dbi":float(g[k]),"peak_angle_deg":float(engine.ANGLES[k]),"gain_at_3_deg":float(g[11])})
(Path(__file__).parent / "sensitivity-results.json").write_text(json.dumps(rows,indent=2),encoding="utf-8")
print(json.dumps(rows,indent=2))
