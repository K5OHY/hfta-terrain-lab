"""The faster core builds (tools/fastcore) must give the stock cores' exact output."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from terrain_lab import engine

ROOT = Path(__file__).resolve().parent


class FastCore(unittest.TestCase):
    def check(self, stock, fast):
        libs = [ROOT / "openhfta" / n for n in (stock, fast)]
        if not all(p.exists() for p in libs):
            self.skipTest("faster core not built here")
        with tempfile.TemporaryDirectory() as no_profiles:   # generated terrain only
            r = subprocess.run([sys.executable, ROOT / "tools/fastcore/check.py", *libs, no_profiles],
                               capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_builtin_antennas(self):
        self.check("libopenytwcore.so", "libopenytwcore_fast.so")

    def test_imported_patterns(self):
        self.check("libopenytwcore_pat.so", "libopenytwcore_pat_fast.so")

    def test_fast_build_is_preferred(self):
        self.assertLess(engine._LIB_NAMES.index("libopenytwcore_fast.so"), engine._LIB_NAMES.index("libopenytwcore.so"))


if __name__ == "__main__":
    unittest.main()
