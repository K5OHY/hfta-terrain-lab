"""Add an antenna to the library from MMANA-GAL .maa models, one pattern per band.

Usage: python add_mmana.py LIBRARY.json ID "Label" "Note" BAND=MHZ:FILE.maa [BAND=MHZ:FILE.maa ...]
e.g.   python add_mmana.py ../../terrain_lab/data/antennas.json hexbeam "Hex beam" "..." 20m=14.15:6bandBBHEX.maa
The .maa files stay with their owner; only the computed free-space patterns go in the library.
"""
import json
import sys

import numpy as np

import mmana


def main(dest, key, label, note, specs):
    lib = json.load(open(dest))
    by_band = {}
    for spec in specs:
        band, rest = spec.split("=", 1)
        mhz, path = rest.split(":", 1)
        s = mmana.run(open(path).read(), float(mhz))
        e = np.arange(0, 91, 1.0)
        g = np.interp(e, s["elev"], s["gain"])
        by_band[band] = {"mhz": float(mhz), "free_space_gain_dbi": round(s["gain_dbi"], 2),
                         "front_to_back_db": round(s["fb_db"], 1), "elev_deg": e.tolist(),
                         "gain_dbi": [round(float(v), 3) for v in g]}
        print(band, by_band[band]["free_space_gain_dbi"], by_band[band]["front_to_back_db"])
    ref = by_band.get("20m") or next(iter(by_band.values()))
    lib[key] = {"label": label, "note": note, "free_space_gain_dbi": ref["free_space_gain_dbi"],
                "front_to_back_db": ref["front_to_back_db"], "feed_ohms": None, "design_mhz": ref["mhz"],
                "design": {"source": "MMANA-GAL model, run in nec2c"}, "check_only": False,
                "elev_deg": ref["elev_deg"], "gain_dbi": ref["gain_dbi"], "by_band": by_band}
    json.dump(lib, open(dest, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:])
