"""The 3D print files (static/stl.js) have to be closed solids, or a slicer refuses them. Needs Node.js."""

import base64
import json
import shutil
import struct
import subprocess
import unittest
from collections import Counter
from pathlib import Path

MODULE = (Path(__file__).resolve().parent / "static" / "stl.js").as_uri()
RUN = """
const { clean, solid } = await import(process.argv[1]), rows = JSON.parse(process.argv[2]), n = rows.length, on = Uint8Array.from(rows.join(""));
clean(on, n, n, 3);
const b = Buffer.from(solid(on, n, 50, (x, y) => 7 + Math.sin(9 * x) + Math.cos(7 * y), 3, "test"));
console.log(JSON.stringify({ on: [...on].join(""), stl: b.toString("base64") }));
"""


def make(rows):
    r = subprocess.run(["node", "--input-type=module", "-e", RUN, MODULE, json.dumps(rows)],
                       capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise AssertionError(r.stderr)
    out = json.loads(r.stdout)
    b = base64.b64decode(out["stl"])
    n = struct.unpack_from("<I", b, 80)[0]
    assert len(b) == 84 + 50 * n
    out["tris"] = [[tuple(struct.unpack_from("<3f", b, 84 + 50 * i + 12 * k)) for k in (1, 2, 3)] for i in range(n)]
    return out


def volume(tris):
    return sum(a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0]) for a, b, c in tris) / 6


@unittest.skipUnless(shutil.which("node"), "Node.js isn't installed")
class Solid(unittest.TestCase):
    def closed(self, tris):
        """Every edge is shared by exactly two triangles, going opposite ways, and the outside faces out."""
        edges = Counter((t[i], t[(i + 1) % 3]) for t in tris for i in range(3))
        self.assertEqual(set(edges.values()), {1})
        self.assertTrue(all((b, a) in edges for a, b in edges))
        self.assertGreater(volume(tris), 0)

    def base(self, tris):
        """The bottom is one flat 50 x 50 mm square."""
        flat = [t for t in tris if all(p[2] == 0 for p in t)]
        area = sum(abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) for a, b, c in flat) / 2
        self.assertAlmostEqual(area, 2500, places=2)
        self.assertEqual({(min(p[k] for t in tris for p in t), max(p[k] for t in tris for p in t)) for k in (0, 1)}, {(0, 50)})

    def test_whole_block(self):
        r = make(["1" * 9] * 9)
        self.closed(r["tris"])
        self.base(r["tris"])
        self.assertEqual(len(r["tris"]), 2 * 81 + 3 * 36)

    def test_cut_out_with_a_hole_and_corners_that_touch(self):
        r = make(["000000000000", "011111100000", "011111100000", "011000110000", "011000111000", "011000110000",
                  "011111111110", "011111000110", "000000111000", "000000111000", "000000000000", "000000000000"])
        self.closed(r["tris"])
        self.base(r["tris"])
        self.assertEqual(min(p[2] for t in r["tris"] for p in t if p[2]), 3)

    def test_specks_go_and_parts_stay(self):
        r = make(["0000000000", "0111100010", "0111100000", "0111101110", "0000001110", "0000001110"] + ["0000000000"] * 4)
        self.assertEqual((r["on"][18], r["on"][11], r["on"][37]), ("0", "1", "1"))
        self.closed(r["tris"])
        self.base(r["tris"])


if __name__ == "__main__":
    unittest.main()
