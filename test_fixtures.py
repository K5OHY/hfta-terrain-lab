"""Results must match the recorded fixtures (see BASELINE.md).

- Engine fixtures: the OpenHFTA core must reproduce its recorded 140 outputs bin
  for bin, from the exact inputs stored in fixtures/engine_fixtures.json.
- Analyze fixtures: the full /api/analyze response for the profile-based cases
  must match field for field. Location-based cases depend on the local terrain
  cache, so they're checked only when that cache gives the same profile.

A deliberate change to results (e.g. a new profile reduction) must update the
fixtures in the same commit and say why.
"""
import json
import unittest
from pathlib import Path

import numpy as np

from terrain_lab import engine, model

FIX = Path(__file__).resolve().parent / "fixtures"


def _close(a, b, path=""):
    """Recursive compare: numbers within 1e-9 (stored rounded), everything else equal."""
    if isinstance(a, dict):
        assert set(a) == set(b), f"{path}: keys {sorted(set(a) ^ set(b))}"
        for k in a:
            _close(a[k], b[k], f"{path}.{k}")
    elif isinstance(a, (list, tuple)):
        assert len(a) == len(b), f"{path}: length {len(a)} != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            _close(x, y, f"{path}[{i}]")
    elif isinstance(a, bool) or a is None or isinstance(a, str):
        assert a == b, f"{path}: {a!r} != {b!r}"
    else:
        assert abs(float(a) - float(b)) <= 1e-9, f"{path}: {a} != {b}"


class EngineFixtures(unittest.TestCase):
    def test_engine_reproduces_recorded_outputs(self):
        data = json.loads((FIX / "engine_fixtures.json").read_text(encoding="utf-8"))
        for c in data["cases"]:
            out = engine.pattern(np.array(c["dist_ft"]), np.array(c["height_ft"]), c["antenna_heights_ft"],
                                 c["antenna_phases"], c["freq_mhz"], c["antenna_type"], c["soil"], c["diffraction"])
            np.testing.assert_allclose(out, c["pattern_db"], atol=1e-5, err_msg=c["name"])


class AnalyzeFixtures(unittest.TestCase):
    def check(self, name):
        rec = json.loads((FIX / "analyze" / f"{name}.json").read_text(encoding="utf-8"))
        req = model.Request.from_dict(rec["request"])
        if req.profile_text is None:
            try:
                d, h, *_ = model.get_profile(req)
            except model.TerrainUnavailable as e:
                self.skipTest(f"terrain unavailable: {e}")
            if [round(float(x), 1) for x in h] != rec["response"]["profile"]["h_m"]:
                self.skipTest("local terrain cache differs from the recorded profile")
        got = json.loads(json.dumps(model.analyze(req), default=float))
        want = rec["response"]
        # Another platform's build of the same upstream commit (e.g. the Linux .so) has its own
        # file name and hash; the numbers must still match exactly.
        ge, we = got["provenance"]["engine"], want["provenance"]["engine"]
        if ge["library"] != we["library"]:
            self.assertEqual(ge["upstream_commit"], we["upstream_commit"])
            ge["library"], ge["sha256"] = we["library"], we["sha256"]
        _close(got, want, name)

    def test_flat(self):
        self.check("flat_dipole35_20m")

    def test_two_ridges(self):
        self.check("two_ridges_dipole35_20m")

    def test_texas_38(self):
        self.check("texas_38_dipole35_20m")

    def test_texas_152(self):
        self.check("texas_152_dipole35_20m")

    def test_bigspring_38(self):
        self.check("bigspring_38_dipole33_20m")

    def test_texas_stack4(self):
        self.check("texas_38_3el_stack4_20m")


if __name__ == "__main__":
    unittest.main(verbosity=2)
