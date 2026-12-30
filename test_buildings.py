"""Buildings (static/buildings.js): the map tiles are read right, and each building is kept once. Needs Node.js."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

RUN = """
const { parse, tidy } = await import(process.argv[1]), { settle, raise, coarser, fits } = await import(process.argv[2]);
const vint = (v) => { const o = []; do { o.push(v % 128 + (v > 127 ? 128 : 0)); v = Math.floor(v / 128); } while (v); return o; }, zig = (v) => (v < 0 ? -2 * v - 1 : 2 * v), part = (k, b) => [...vint(k * 8 + 2), ...vint(b.length), ...b], text = (k, s) => part(k, [...Buffer.from(s)]);
const shape = (rings) => { const o = []; let x = 0, y = 0; for (const r of rings) { r.forEach(([a, b], i) => { if (i < 2) o.push(i ? 2 | (r.length - 1) << 3 : 9); o.push(zig(a - x), zig(b - y)); x = a; y = b; }); o.push(15); } return o.flatMap(vint); };
const layer = (name, feats) => { const keys = [], vals = [], f = feats.map(([props, rings]) => part(2, [...part(2, Object.entries(props).flatMap(([k, v]) => { keys.push(k); vals.push(v); return [...vint(keys.length - 1), ...vint(vals.length - 1)]; })), 24, 3, ...part(4, shape(rings))])); const num = (v) => { const b = Buffer.alloc(8); b.writeDoubleLE(v); return [25, ...b]; }; return part(3, [...text(1, name), ...f.flat(), ...keys.flatMap((k) => text(3, k)), ...vals.flatMap((v) => part(4, typeof v === "string" ? text(1, v) : typeof v === "boolean" ? [56, +v] : num(v))), 40, ...vint(4096)]); };
const box = (x, y, a, b) => [[x, y], [x + a, y], [x + a, y + b], [x, y + b]], hole = (x, y, a, b) => box(x, y, a, b).reverse();
const west = Uint8Array.from([...layer("building", [
  [{ id: "a", height: 30 }, [box(10, 10, 100, 100), hole(40, 40, 20, 20)]], [{ id: "b", num_floors: 4 }, [box(200, 10, 50, 50)]], [{ id: "c" }, [box(300, 10, 40, 40)]],
  [{ id: "d", height: 50, has_parts: true }, [box(400, 10, 100, 100)]], [{ id: "e", height: 9, is_underground: true }, [box(600, 10, 40, 40)]], [{ id: "f", height: 12 }, [box(4080, 500, 80, 40)]]]),
  ...layer("building_part", [[{ id: "p", building_id: "d", height: 20 }, [box(400, 10, 100, 50)]], [{ id: "q", building_id: "d", height: 50, min_height: 20 }, [box(400, 60, 100, 50)]]])]);
const east = Uint8Array.from(layer("building", [[{ id: "f", height: 12 }, [box(-16, 500, 80, 40)]]]));
const raw = parse(west, 3786, 6611);
// a laser scan in feet over a slope: a dome, a flat roof with a bird over it, a building not yet built, and a hole in the points
const R = 6378137, n = 200, x0 = -96.8 * Math.PI / 180 * R, y0 = 3865000, span = 240, land = (la, lo) => 150 + (lo * Math.PI / 180 * R - x0) * .05, top = new Float32Array(n * n), low = new Float32Array(n * n).fill(1e9);
const la = (y) => Math.atan(Math.sinh(y / R)) * 180 / Math.PI, lo = (x) => x / R * 180 / Math.PI, cell = span / n;
for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
  const x = (i + .5) * cell, y = span - (j + .5) * cell, r = Math.hypot(x - 60, y - 60), g = 150 + x * .05; let h = 0;
  if (r < 40) h = 10 + 20 * (1 - (r / 40) ** 2); if (x > 140 && x < 180 && y > 40 && y < 80) h = 25;
  top[j * n + i] = (g + h) / .3048006; if (!h) low[j * n + i] = g / .3048006;
}
top[Math.round((240 - 60) / cell) * n + Math.round(160 / cell)] += 900; for (let k = 0; k < 9; k++) top[150 * n + 45 + k] = -1e9;
const ring = (l) => [l.map(([x, y]) => [la(y0 + y), lo(x0 + x)])], sq = (x, y, s) => ring([[x, y], [x + s, y], [x + s, y + s], [x, y + s]]), box4 = [x0, y0, x0 + span, y0 + span];
const g = settle([{ top, low }], n, n, box4, land), s = { nx: n, ny: n, box: box4, top: g };
const got = raise([{ h: 8, guess: true, m2: 3500, low: 0, rings: ring(Array.from({ length: 40 }, (_, i) => [60 + 39 * Math.cos(i * .157), 60 + 39 * Math.sin(i * .157)])) }, { h: 9, guess: false, m2: 1100, low: 0, rings: sq(140, 40, 40) }, { h: 84, guess: false, m2: 1100, low: 0, rings: sq(140, 140, 40) }, { h: 5, guess: true, m2: 1100, low: 0, rings: sq(220, 100, 40) }], s, land);
const roof = got.list[0].roof, scan = { shaped: got.shaped, dome: [Math.min(...roof.h), Math.max(...roof.h)], h: got.list.map((q) => q.h), roofs: got.list.map((q) => !!q.roof), small: coarser(roof, 4).h.length / roof.h.length, wrong: settle([{ top, low }], n, n, box4, () => 900), fits: [fits([-96.82, 32.77, -96.79, 32.79]), fits([-97, 32, -96, 33])] };
process.stdout.write(JSON.stringify({ scan, count: raw.length, list: tidy([...raw, ...parse(east, 3787, 6611)]) }));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js isn't installed")
class Buildings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = subprocess.run(["node", "--input-type=module", "-e", RUN, *((Path(__file__).resolve().parent / "static" / f).as_uri() for f in ("buildings.js", "scan.js"))], capture_output=True, text=True, timeout=60)
        if r.returncode:
            raise AssertionError(r.stderr)
        cls.d = json.loads(r.stdout)

    def test_heights_and_holes(self):
        a, b, c = self.d["list"][:3]
        self.assertEqual((a["h"], a["guess"], len(a["rings"]), [len(r) for r in a["rings"]]), (30, False, 2, [4, 4]))
        self.assertAlmostEqual(b["h"], 13.2)                                       # from its floors
        self.assertTrue(c["guess"])                                                # nothing known
        side = 40075017 / 2 ** 14 / 4096 * .8406                                   # meters in a step at this latitude
        self.assertAlmostEqual(a["m2"], (100 * 100 - 20 * 20) * side ** 2, delta=3)

    def test_parts_take_the_place_of_their_building(self):
        self.assertEqual(self.d["count"], 7)                                       # nothing underground
        self.assertEqual([(q["low"], q["h"]) for q in self.d["list"][3:]], [(0, 12), (0, 20), (20, 50)])

    def test_place_and_no_doubles(self):
        lat, lon = self.d["list"][0]["rings"][0][0]
        self.assertAlmostEqual(lon, -96.8115, delta=.001)
        self.assertAlmostEqual(lat, 32.8056, delta=.02)
        self.assertEqual(sum(q["h"] == 12 for q in self.d["list"]), 1)             # it's on two tiles

    def test_scanned_roofs(self):
        s = self.d["scan"]
        self.assertEqual(s["roofs"], [True, False, False, False])                  # only the dome has a shape worth drawing
        self.assertAlmostEqual(s["dome"][1], 30, delta=.6)                         # feet read as meters, on our own ground
        self.assertAlmostEqual(s["dome"][0], 10.5, delta=1.5)
        self.assertAlmostEqual(s["h"][1], 25, delta=.3)                            # the bird is gone
        self.assertEqual(s["h"][2:], [84, 5])                                      # built after the scan, and past its edge: as mapped
        self.assertLess(s["small"], .1)
        self.assertIsNone(s["wrong"])                                              # a scan that isn't of this land
        self.assertEqual(s["fits"], [True, False])


if __name__ == "__main__":
    unittest.main()
