"""Puzzle pieces (static/puzzle-cut.js) have to be closed solids that fit each other, or they can't be printed. Needs Node.js."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent / "static"
RUN = """
const P = await import(process.argv[1]), M = await (await import(process.argv[2])).default(); M.setup();
const n = 100, size = 100, z = new Float32Array((n + 1) ** 2);
for (let j = 0; j <= n; j++) for (let i = 0; i <= n; i++) z[j * (n + 1) + i] = 4 + 14 * Math.exp(-((i - 60) ** 2 + (j - 40) ** 2) / 900) + Math.sin(i / 5) * Math.cos(j / 7) + 1;
const land = { n, size, z, low: Math.min(...z), top: Math.max(...z) };
const open = (p) => { const e = new Map(); for (let i = 0; i < p.f.length; i += 3) for (const [a, b] of [[0, 1], [1, 2], [2, 0]]) { const k = p.f[i + a] + "," + p.f[i + b]; e.set(k, (e.get(k) || 0) + 1); } let bad = 0; for (const [k, c] of e) if (c !== 1 || e.get(k.split(",").reverse().join()) !== 1) bad++; return bad; };
const vol = (p) => { let s = 0; const at = (k) => [p.v[3 * k], p.v[3 * k + 1], p.v[3 * k + 2]]; for (let i = 0; i < p.f.length; i += 3) { const [a, b, c] = [at(p.f[i]), at(p.f[i + 1]), at(p.f[i + 2])]; s += a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0]); } return s / 6; };
const tell = (l) => l.map((p) => ({ name: p.name, layer: p.layer, open: p.parts.reduce((s, q) => s + open(q), 0), vol: p.parts.reduce((s, q) => s + vol(q), 0), colors: p.parts.map((q) => q.color), box: p.box }));
const solid = (p) => M.Manifold.union(p.parts.map((q) => new M.Manifold(new M.Mesh({ numProp: 3, vertProperties: q.v, triVerts: q.f }))));
const run = (f, o) => { const a = []; f(M, land, o, (p) => a.push(p)); return a; };
const o = { rows: 4, cols: 5, seed: 7, gap: .2, numbers: true, colors: 3 }, jig = run(P.cutJigsaw, o), lay = run(P.cutLayers, { layers: 6, thick: 2.4, numbers: true, colors: 3 });
const shared = [0, 1].flatMap((i) => run(P.cutJigsaw, { ...o, share: [i, 2] })).map((p) => p.no).sort((a, b) => a - b);
let whole = 0; for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) { const q = j * (n + 1) + i; whole += (z[q] * 2 + z[q + n + 1] + z[q + 1] + z[q + n + 2] * 2) / 6; }
const put = P.plates(jig, 180), laid = put.map((l) => l.map((q) => solid(q.piece).translate([q.dx, q.dy, 0])));
const clash = Math.max(...laid.flatMap((l) => l.flatMap((a, i) => l.slice(i + 1).map((b) => a.intersect(b).volume()))));
const reach = put.flat().map((q) => [q.piece.box[0][0] + q.dx, q.piece.box[0][1] + q.dy, q.piece.box[1][0] + q.dx, q.piece.box[1][1] + q.dy]);
const apart = Math.min(...jig.slice(1).map((p) => solid(p).minGap(solid(jig[0]), 5)));
const file = Buffer.from(await P.threemf(put[0], "A & B", ["#111111", "#222222", "#333333"])).toString("base64");
const sq = (x, y, a, b) => [[x, y], [x, y + b], [x + a, y + b], [x + a, y]], house = (x, y, a, b, low, top, hole) => ({ rings: hole ? [sq(x, y, a, b), hole] : [sq(x, y, a, b)], box: [x, y, x + a, y + b], low, top });
const city = { ...land, houses: [house(10, 10, 6, 8, 2, 30), house(16, 10, 5, 5, 2, 24), house(23, 70, 12, 12, 2, 40, sq(26, 73, 6, 6)), house(97, 50, 9, 5, 2, 20), { ...house(60, 10, 12, 10, 2, 26), roof: { nx: 8, ny: 6, x0: 58, x1: 74, y0: 8, y1: 22, z: Float32Array.from({ length: 48 }, (_, i) => 20 + (i % 8) * .8) } }] }, cutTown = (o) => { const a = []; P.cutJigsaw(M, city, o, (p) => a.push(p)); return a; };
const town = cutTown(o), one = cutTown({ ...o, rows: 1, cols: 1, gap: 0, numbers: false, colors: 1 }), oneTwo = cutTown({ ...o, rows: 1, cols: 1, gap: 0, numbers: false, colors: 2 });
process.stdout.write(JSON.stringify({ town: tell(town), one: tell(one), oneTwo: tell(oneTwo), jig: tell(jig), lay: tell(lay), tray: tell([P.tray(M, size, o, true)]), whole, shared, clash, reach, apart, file, placed: put.flat().length, stl: P.stl(put[0], "x").byteLength, same: JSON.stringify(P.jigsaw(100, 4, 4, 9)) === JSON.stringify(P.jigsaw(100, 4, 4, 9)), other: JSON.stringify(P.jigsaw(100, 4, 4, 9)) === JSON.stringify(P.jigsaw(100, 4, 4, 8)), grids: [16, 36, 60, 100, 256].map((k) => P.grid(k)) }));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js isn't installed")
class Puzzle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = subprocess.run(["node", "--input-type=module", "-e", RUN, (HERE / "puzzle-cut.js").as_uri(), (HERE / "vendor/manifold/manifold.js").as_uri()], capture_output=True, text=True, timeout=60)
        if r.returncode:
            raise AssertionError(r.stderr)
        cls.d = json.loads(r.stdout)

    def test_every_piece_is_a_closed_solid(self):
        for p in self.d["jig"] + self.d["lay"] + self.d["tray"]:
            self.assertEqual(p["open"], 0, p["name"])
            self.assertGreater(p["vol"], 5, p["name"])
            self.assertAlmostEqual(p["box"][0][2], 0, places=3)                      # flat on the printer

    def test_the_pieces_make_up_the_land(self):
        total = sum(p["vol"] for p in self.d["jig"])
        self.assertEqual(len(self.d["jig"]), 20)
        self.assertLess(total, self.d["whole"])                                    # the gaps and the numbers take a little
        self.assertGreater(total, .95 * self.d["whole"])
        self.assertAlmostEqual(self.d["apart"], .2, delta=.03)
        self.assertEqual(self.d["shared"], list(range(1, 21)))

    def test_buildings_stand_on_the_land(self):
        for p in self.d["town"] + self.d["one"] + self.d["oneTwo"]:
            self.assertEqual(p["open"], 0, p["name"])
        (one,), (two,) = self.d["one"], self.d["oneTwo"]
        self.assertAlmostEqual(one["vol"], two["vol"], delta=1)                    # the same print in one color or two
        self.assertEqual(two["colors"], [0, 1])
        self.assertGreater(one["vol"], self.d["whole"] + 48 * 12 + 25 * 6 + 108 * 22)
        self.assertAlmostEqual(one["box"][1][2], 40, places=3)
        self.assertAlmostEqual(one["box"][1][0], 100, places=3)                    # cut off at the edge of the land
        self.assertIn(2, {c for p in self.d["town"] for c in p["colors"]})
        self.assertGreater(sum(p["vol"] for p in self.d["town"]), sum(p["vol"] for p in self.d["jig"]))

    def test_same_number_cuts_the_same_puzzle(self):
        self.assertTrue(self.d["same"])
        self.assertFalse(self.d["other"])

    def test_plates_hold_every_piece_without_touching(self):
        self.assertEqual(self.d["placed"], 20)
        self.assertLess(self.d["clash"], 1e-6)
        self.assertTrue(all(q[0] >= 7.9 and q[1] >= 7.9 and q[2] <= 172.1 and q[3] <= 172.1 for q in self.d["reach"]))

    def test_layers_and_colors_go_from_low_to_high(self):
        low = [p["colors"][0] for p in self.d["lay"]]
        self.assertEqual(low, sorted(low))
        self.assertEqual(set(low), {0, 1, 2})
        self.assertEqual({c for p in self.d["jig"] for c in p["colors"]}, {0, 1, 2})

    def test_grids(self):
        self.assertEqual([g["rows"] * g["cols"] for g in self.d["grids"] if g["rows"] == g["cols"]], [16, 36, 100, 256])
        self.assertLess(abs(self.d["grids"][2]["rows"] * self.d["grids"][2]["cols"] - 60), 5)

    def test_color_file(self):
        import base64
        import io
        import zipfile
        import xml.etree.ElementTree as E

        z = zipfile.ZipFile(io.BytesIO(base64.b64decode(self.d["file"])))
        self.assertIsNone(z.testzip())
        m = E.fromstring(z.read("3D/3dmodel.model"))
        ns = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
        ids = {o.get("id") for o in m.iter(ns + "object")}
        self.assertTrue(all(c.get("objectid") in ids for c in m.iter(ns + "component")))
        self.assertTrue(all(i.get("objectid") in ids for i in m.iter(ns + "item")))
        parts = E.fromstring(z.read("Metadata/model_settings.config"))
        self.assertTrue(all(p.get("id") in ids for p in parts.iter("part")))
        self.assertEqual({e.get("value") for p in parts.iter("part") for e in p if e.get("key") == "extruder"}, {"1", "2", "3"})
        # Either of these makes Bambu Studio open it as a whole project and reset the person's printer and nozzle
        self.assertNotIn("Metadata/project_settings.config", z.namelist())
        self.assertNotIn(b"BambuStudio", z.read("3D/3dmodel.model"))


if __name__ == "__main__":
    unittest.main()
