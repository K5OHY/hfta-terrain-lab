"""Uploaded .PRO checks and the terrain sensitivity check (no network needed)."""
import os
import unittest

import numpy as np

from terrain_lab import model, terrain

try:
    from terrain_lab import engine
    engine.info()
    HAVE_ENGINE = True
except Exception:
    HAVE_ENGINE = False

RIDGE = "feet\n" + "".join(f"{d}, {100 + (d / 50 if d < 3000 else 60)}\n" for d in range(0, 14000, 100))


class ParsePro(unittest.TestCase):
    def test_commas_tabs_and_units(self):
        d, h, units = terrain.parse_pro_units("Feet\n0,100\n100\t90\n200 ; 80\n")
        self.assertEqual(units, "feet")
        self.assertAlmostEqual(d[1], 30.48, places=2)
        self.assertAlmostEqual(h[2], 80 / 3.28084, places=3)

    def test_no_header_means_meters(self):
        _, h, units = terrain.parse_pro_units("0 1\n30 2\n60 3\n")
        self.assertIsNone(units)
        self.assertEqual(list(h), [1, 2, 3])

    def test_bad_rows(self):
        with self.assertRaises(ValueError):
            terrain.parse_pro("meters\n0 1\n30 x\n60 3\n")
        with self.assertRaises(ValueError):
            terrain.parse_pro("meters\n0 1\n60 2\n30 3\n")


class CheckProfile(unittest.TestCase):
    def test_summary_and_clean_file(self):
        c = model.check_profile(RIDGE)
        self.assertEqual(c["units"], "feet")
        self.assertEqual(c["points"], 140)
        self.assertAlmostEqual(c["length_m"], 13900 / 3.28084, delta=0.2)
        d, h, units = terrain.parse_pro_units(c["pro_meters"])
        self.assertEqual(units, "meters")
        self.assertEqual(len(d), 140)

    def test_notes(self):
        c = model.check_profile("0 10\n100 12\n200 15\n")
        self.assertTrue(any("meters are assumed" in n for n in c["notes"]))
        self.assertTrue(any("only 200 m" in n for n in c["notes"]))
        long = "meters\n" + "".join(f"{d} {d % 37}\n" for d in range(0, 9000, 30))
        self.assertTrue(any("engine takes" in n for n in model.check_profile(long)["notes"]))

    def test_empty(self):
        with self.assertRaises(model.InputError):
            model.check_profile("  \n")


@unittest.skipUnless(HAVE_ENGINE, "OpenHFTA core library not built")
class Sensitivity(unittest.TestCase):
    def test_profile_file(self):
        s = model.sensitivity(model.Request(profile_text=RIDGE, ant="3el", band="20m", h_ft=60))
        labels = [x["label"] for x in s["rows"]]
        self.assertEqual(labels[0], "As analyzed")
        self.assertNotIn("Heading −1°", labels)          # no headings for a file
        self.assertIn(s["level"], ("robust", "moderate", "sensitive"))
        base = model.analyze(model.Request(profile_text=RIDGE, ant="3el", band="20m", h_ft=60))
        self.assertAlmostEqual(s["rows"][0]["mean_db"], base["summary"]["metrics"]["low"]["mean_db_diff"], places=2)

    def test_flat_is_robust(self):
        flat = "meters\n" + "".join(f"{d} 100\n" for d in range(0, 4500, 30))
        s = model.sensitivity(model.Request(profile_text=flat, ant="dipole", band="20m", h_ft=40))
        self.assertEqual(s["level"], "robust")
        labels = [x["label"] for x in s["rows"]]
        self.assertIn("Antenna 1 ft lower", labels)
        self.assertIn("Antenna 1 ft higher", labels)
        self.assertIsNone(s["height_artifact"])


class HeightArtifact(unittest.TestCase):
    """N6BV's ±1 ft check, on made-up curves."""

    def curves(self):
        base = 10 - 0.02 * (model.ANGLES - 8) ** 2
        return {-1: base - 0.1, 0: base.copy(), 1: base + 0.1}

    def test_smooth_curves_pass(self):
        self.assertIsNone(model._height_artifact(self.curves()))

    def test_spike_only_at_chosen_height(self):
        c = self.curves()
        i = int(np.argmin(abs(model.ANGLES - 9)))
        c[0][i] += 2.5
        a = model._height_artifact(c)
        self.assertEqual((a["deg"], a["kind"]), (float(model.ANGLES[i]), "spike"))
        self.assertGreaterEqual(a["db"], 2)

    def test_bump_shared_by_neighbours_is_terrain(self):
        c = self.curves()
        i = int(np.argmin(abs(model.ANGLES - 9)))
        for k in c:
            c[k][i] -= 2.5
        self.assertIsNone(model._height_artifact(c))

    def test_deep_null_is_ignored(self):
        c = self.curves()
        i = int(np.argmin(abs(model.ANGLES - 30)))   # ~-11 dB below the peak
        c[0][i] += 3
        self.assertIsNone(model._height_artifact(c))


class EngineNaN(unittest.TestCase):
    """A steep mountain profile (Guadalupe Mountains, heading 180°, 10 m) made the core
    return NaN at one angle, which broke the JSON response with a 500."""

    def test_single_nan_bins_are_filled(self):
        from terrain_lab import engine
        g = np.array([1.0, 2.0, float("nan"), 4.0, 5.0])
        self.assertEqual(engine._fill_nonfinite(g.copy()).tolist(), [1.0, 2.0, 3.0, 4.0, 5.0])
        with self.assertRaises(ValueError):
            engine._fill_nonfinite(np.full(8, np.nan))

    def test_mountain_profile_gives_a_finite_result(self):
        import json
        text = open(os.path.join(os.path.dirname(__file__), "fixtures", "guadalupe_180_nan.pro")).read()
        r = model.analyze(model.Request(ant="dipole", band="10m", h_ft=20, profile_text=text))
        json.dumps(r, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
