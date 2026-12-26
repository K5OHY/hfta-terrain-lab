"""The 3D print files (static/stl.js) have to be closed solids, or a slicer refuses them. Needs Node.js."""

import base64
import shutil
import struct
import subprocess
import unittest
from collections import Counter
from pathlib import Path

MODULE = (Path(__file__).resolve().parent / "static" / "stl.js").as_uri()
RUN = """
const { solid } = await import(process.argv[1]), n = Number(process.argv[2]);
process.stdout.write(Buffer.from(solid(n, 50, (x, y) => 7 + Math.sin(9 * x) + Math.cos(7 * y), "test")).toString("base64"));
"""


def make(n):
    r = subprocess.run(["node", "--input-type=module", "-e", RUN, MODULE, str(n)], capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise AssertionError(r.stderr)
    b = base64.b64decode(r.stdout)
    count = struct.unpack_from("<I", b, 80)[0]
    assert len(b) == 84 + 50 * count
    return [[tuple(struct.unpack_from("<3f", b, 84 + 50 * i + 12 * k)) for k in (1, 2, 3)] for i in range(count)]


def volume(tris):
    return sum(a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0]) for a, b, c in tris) / 6


@unittest.skipUnless(shutil.which("node"), "Node.js isn't installed")
class Solid(unittest.TestCase):
    def test_closed_block_on_a_square_base(self):
        tris = make(9)
        self.assertEqual(len(tris), 2 * 81 + 3 * 36)
        edges = Counter((t[i], t[(i + 1) % 3]) for t in tris for i in range(3))      # each shared by two triangles, going opposite ways
        self.assertEqual(set(edges.values()), {1})
        self.assertTrue(all((b, a) in edges for a, b in edges))
        self.assertGreater(volume(tris), 0)                                          # the outside faces out
        flat = [t for t in tris if all(p[2] == 0 for p in t)]
        self.assertAlmostEqual(sum(abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) for a, b, c in flat) / 2, 2500, places=2)
        self.assertEqual({(min(p[k] for t in tris for p in t), max(p[k] for t in tris for p in t)) for k in (0, 1)}, {(0, 50)})


if __name__ == "__main__":
    unittest.main()
