"""Imported antenna patterns: parsing, checks, and the patched core."""
import os
import os
import unittest
from pathlib import Path

import numpy as np

from terrain_lab import engine, model, patterns

FIX = Path(__file__).parent / "fixtures" / "patterns"
try:
    engine.info()
    HAVE_PAT = engine.user_patterns_available()
except Exception:
    HAVE_PAT = False

EZNEC = """EZNEC ver. 7.0
3 el yagi      12/9/2026     1:00:00 PM
 --------------- FAR FIELD TABLE ---------------
Frequency = 14.2 MHz
Azimuth angle = 0 deg.
Free Space
 Deg     V dB      H dB      Tot dB
""" + "".join(f"{a:5.1f}    -99.99    {7.5 - 3 * (a / 50) ** 2:6.2f}    {7.5 - 3 * (a / 50) ** 2:6.2f}\n"
              for a in range(-90, 91, 2))


class Parse(unittest.TestCase):
    def test_nec_free_space(self):
        p = patterns.parse((FIX / "yagi3.out").read_text())
        self.assertEqual(p["format"], "NEC output")
        self.assertEqual(p["freq_mhz"], 14.2)
        self.assertAlmostEqual(p["gain_0_dbi"], 7.76, places=2)
        self.assertEqual(len(p["elev_deg"]), 91)
        self.assertLess(p["gain_dbi"][90], p["gain_dbi"][0])

    def test_nec_over_ground_rejected(self):
        with self.assertRaisesRegex(patterns.PatternError, "FREE SPACE"):
            patterns.parse((FIX / "yagi3_ground.out").read_text())

    def test_eznec_table_uses_horizontal(self):
        p = patterns.parse(EZNEC)
        self.assertEqual(p["format"], "table")
        self.assertAlmostEqual(p["gain_dbi"][0], 7.5, places=2)
        self.assertAlmostEqual(p["gain_dbi"][50], 4.5, places=2)
        self.assertEqual(p["half_power_deg"], 50.0)

    def test_two_columns(self):
        txt = "".join(f"{a},{2.15 - 0.001 * a * a}\n" for a in range(0, 91, 5))
        p = patterns.parse(txt)
        self.assertAlmostEqual(p["gain_dbi"][10], 2.05, places=2)

    def test_zenith_angles(self):
        txt = "theta, gain\n" + "".join(f"{t}, {6 - 0.0008 * (90 - t) ** 2}\n" for t in range(0, 181, 1))
        p = patterns.parse(txt)
        self.assertAlmostEqual(p["gain_0_dbi"], 6.0, places=2)

    def test_too_short_or_coarse(self):
        with self.assertRaisesRegex(patterns.PatternError, "at least"):
            patterns.parse("".join(f"{a} 5\n" for a in range(0, 21, 2)))
        with self.assertRaisesRegex(patterns.PatternError, "apart"):
            patterns.parse("".join(f"{a} 5\n" for a in range(0, 91, 10)))

    def test_vertical_rejected(self):
        txt = " Deg     V dB      H dB      Tot dB\n" + "".join(f"{a}  1.0  -20  1.0\n" for a in range(0, 91, 1))
        with self.assertRaisesRegex(patterns.PatternError, "vertically"):
            patterns.parse(txt)

    def _csv(self, header, *gains):
        return header + "\n" + "".join(",".join(map(str, (a, *gains))) + "\n" for a in range(0, 91))

    def test_unknown_polarization_warns(self):
        for txt in (self._csv("elevation,gain dBi", 2.1), "".join(f"{a} 2.1\n" for a in range(0, 91))):
            self.assertIn("horizontal or vertical", patterns.parse(txt)["warnings"][0])
        self.assertEqual(patterns.parse(self._csv("elevation,hor dB", 2.1))["warnings"], [])

    def test_only_vertical_gain_rejected(self):
        for txt in (self._csv("elevation,vert dB", 2.1), self._csv("elevation,vert dB,total", 2.0, 2.1)):
            with self.assertRaisesRegex(patterns.PatternError, "vertically"):
                patterns.parse(txt)

    def test_partly_vertical_says_what_is_left_out(self):
        # a dipole tilted 40 degrees: V -1.7, H -0.2, total 2.2 dBi
        for txt in (self._csv("elevation,vert,hor,total", -1.7, -0.2, 2.12), self._csv("elevation,hor,total", -0.2, 2.12)):
            p = patterns.parse(txt)
            self.assertIn("2.3 dB weaker", p["warnings"][0])
            self.assertAlmostEqual(p["gain_0_dbi"], -0.2)
        self.assertEqual(patterns.parse(self._csv("elevation,vert,hor,total", -20, 2.1, 2.13))["warnings"], [])
        self.assertEqual(patterns.parse(EZNEC)["warnings"], [])


@unittest.skipUnless(HAVE_PAT, "patched OpenHFTA core (tools/userpat) not built")
class PatchedCore(unittest.TestCase):
    BW = {"Dipole": 90, "3-el Yagi": 65, "8-el Yagi": 45}
    GF = {"Dipole": 1.281, "3-el Yagi": 2.239, "8-el Yagi": 3.981}

    def test_builtin_shape_reproduced(self):
        """A table holding HFTA's own element shape gives HFTA's own result."""
        d = np.arange(0, 4410, 30) * 3.28084
        h = np.where(d < 1500, d / 20, 75.0) + 300
        grid = np.arange(engine.USER_TABLE_N) * engine.USER_TABLE_STEP
        for ant in self.BW:
            amp = np.cos(np.radians(grid) * 60 / self.BW[ant]) * self.GF[ant] / engine.DIPOLE_FIELD
            for hs, ph in (([60], [1]), ([40, 80], [1, -1])):
                a = engine.pattern(d, h, hs, ph, 14.2, ant)
                b = engine.pattern(d, h, hs, ph, 14.2, ant, user_amp=amp.astype(np.float32))
                np.testing.assert_allclose(a, b, atol=1e-3, err_msg=f"{ant} {hs}")

    def test_stock_core_untouched_after_use(self):
        d = np.arange(0, 4410, 30) * 3.28084
        h = np.full(len(d), 300.0)
        before = engine.pattern(d, h, [60], [1], 14.2, "3-el Yagi")
        engine.pattern(d, h, [60], [1], 14.2, "Dipole", user_amp=np.full(901, 3.0, np.float32))
        np.testing.assert_array_equal(before, engine.pattern(d, h, [60], [1], 14.2, "3-el Yagi"))

    def test_analyze_with_import(self):
        flat = "meters\n" + "".join(f"{x} 100\n" for x in range(0, 4500, 30))
        nec = (FIX / "yagi3.out").read_text()
        a = model.analyze(model.Request(profile_text=flat, ant="custom", pattern_text=nec,
                                        pattern_name="yagi3.out", band="20m", h_ft=60))
        b = model.analyze(model.Request(profile_text=flat, ant="3el", band="20m", h_ft=60))
        self.assertIn("pattern_import", a)
        # 7.76 dBi free space vs HFTA's 7.0 dBi built-in 3-el: about 0.76 dB more at the peak
        self.assertAlmostEqual(a["summary"]["core_peak"]["dbi"] - b["summary"]["core_peak"]["dbi"], 0.76, delta=0.15)
        self.assertEqual(a["summary"]["core_peak"]["deg"], b["summary"]["core_peak"]["deg"])

    def test_missing_file(self):
        flat = "meters\n" + "".join(f"{x} 100\n" for x in range(0, 4500, 30))
        with self.assertRaises(model.InputError):
            model.analyze(model.Request(profile_text=flat, ant="custom", band="20m", h_ft=60))

class MmanaImport(unittest.TestCase):
    """MMANA .maa files are modeled with nec2c in free space at the analysis band's frequency."""

    def setUp(self):
        from terrain_lab import maa
        if not maa.available():
            self.skipTest("nec2c not installed")
        self.text = open(os.path.join(os.path.dirname(__file__), "fixtures", "patterns", "dipole.maa")).read()

    def test_dipole_matches_free_space_theory(self):
        p = patterns.parse(self.text, "dipole.maa")
        self.assertEqual(p["format"], "MMANA model")
        self.assertAlmostEqual(p["gain_0_dbi"], 2.15, delta=0.2)      # half-wave dipole broadside
        self.assertEqual(p["peak_deg"], 0.0)
        self.assertAlmostEqual(p["gain_dbi"][90], p["gain_0_dbi"], delta=0.5)   # broadside cut is round overhead too
        self.assertAlmostEqual(p["freq_mhz"], 14.15)

    def test_runs_at_the_band_frequency(self):
        p = patterns.parse(self.text, "dipole.maa", freq_mhz=21.2)
        self.assertAlmostEqual(p["freq_mhz"], 21.2)
        self.assertTrue(any("modeled at 21.2 MHz" in n for n in p["notes"]))

    def test_bad_file_gets_a_plain_reason(self):
        with self.assertRaises(patterns.PatternError):
            patterns.parse("x\n*\n14\n***Wires***\nnope\n", "bad.maa")


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE_PAT, "patched OpenHFTA core (tools/userpat) not built")
class Library(unittest.TestCase):
    FLAT = "meters\n" + "".join(f"{x} 100\n" for x in range(0, 4500, 30))

    def test_listed_and_runs(self):
        ids = {a["id"]: a for a in model.options()["antennas"]}
        for k in ("inv_v", "delta", "moxon", "hexbeam", "quad2", "quad3", "lpda", "yagi7", "yagi10"):
            self.assertEqual(ids[k]["group"], "modeled")
            r = model.analyze(model.Request(profile_text=self.FLAT, ant=k, band="20m", h_ft=70))
            self.assertEqual(r["model"]["label"], "OpenHFTA · modeled antenna")
            # flat ground adds up to 6 dB at the lobe; a narrow beam keeps a little less at 13-14°
            fs = model.LIBRARY[k]["free_space_gain_dbi"]
            self.assertTrue(fs + 4.5 < r["summary"]["core_flat_peak"]["dbi"] < fs + 6.2, msg=k)
        self.assertNotIn("ref_yagi3", ids)          # check-only models stay out of the list

    def test_hexbeam_per_band(self):
        a = model.analyze(model.Request(profile_text=self.FLAT, ant="hexbeam", band="10m", h_ft=40))
        self.assertIn("4.5 dBi", a["warnings"][0])
        with self.assertRaisesRegex(model.InputError, "modeled for"):
            model.analyze(model.Request(profile_text=self.FLAT, ant="hexbeam", band="30m", h_ft=40))

    def test_delta_loop_height(self):
        r = lambda **k: model.Request(profile_text=self.FLAT, ant="delta", **k)
        low = model.loop_min_ft("delta", 14.15)
        self.assertTrue(12 < low < 15)
        self.assertEqual(model.loop_min_ft("quad2", 14.15), 0)
        self.assertTrue(any("too low" in w for w in model.analyze(r(band="40m", h_ft=15))["warnings"]))
        self.assertFalse(any("too low" in w for w in model.analyze(r(band="20m", h_ft=30))["warnings"]))

    def test_gain_order(self):
        g = {k: v["free_space_gain_dbi"] for k, v in model.LIBRARY.items()}
        self.assertLess(g["moxon"], g["quad2"])
        self.assertLess(g["yagi7"], g["yagi10"])
