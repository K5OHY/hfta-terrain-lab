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
const { clean, solid } = await import(process.argv[1]), { rows, clear } = JSON.parse(process.argv[2]);
const ny = rows.length, nx = rows[0].length, on = Uint8Array.from(rows.join("")), pieces = clear ? clean(on, nx, ny, 3) : 1;
const b = Buffer.from(solid(on, nx, ny, nx, ny, (x, y) => 3 + Math.sin(9 * x) + Math.cos(7 * y), "test"));
console.log(JSON.stringify({ pieces, on: [...on].join(""), stl: b.toString("base64") }));
"""


def make(rows, clear=True):
    r = subprocess.run(["node", "--input-type=module", "-e", RUN, MODULE, json.dumps({"rows": rows, "clear": clear})],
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

    def test_whole_block(self):
        r = make(["1" * 12] * 8, clear=False)
        self.closed(r["tris"])
        self.assertEqual(len(r["tris"]), 2 * 96 + 3 * 40)
        self.assertEqual(min(p[2] for t in r["tris"] for p in t), 0)

    def test_cut_out_with_a_hole_and_corners_that_touch(self):
        r = make(["000000000000", "011111100000", "011111100000", "011000110000", "011000111000", "011000110000", "011111111110", "011111000110", "000000111000"])
        self.assertEqual(r["pieces"], 1)
        self.closed(r["tris"])

    def test_specks_go_and_parts_stay(self):
        r = make(["1111000001", "1111000000", "1111011110", "0000011110", "0000011110"])
        self.assertEqual((r["pieces"], r["on"][9]), (2, "0"))
        self.closed(r["tris"])


if __name__ == "__main__":
    unittest.main()
