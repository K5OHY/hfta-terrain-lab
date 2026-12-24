"""Site score (Figure of Merit) and arrival-angle statistics."""
import math
import unittest

import numpy as np

from terrain_lab import aoa, model

ANGLES = model.ANGLES


class FigureOfMerit(unittest.TestCase):
    def test_constant_pattern_gives_its_gain(self):
        pct = np.zeros(40)
        pct[[4, 9, 14]] = [20, 30, 50]
        fom, used = aoa.figure_of_merit(np.full(len(ANGLES), 10.0), ANGLES, pct)
        self.assertAlmostEqual(fom, 10.0, places=6)
        self.assertAlmostEqual(used, 100.0)

    def test_matches_openhfta_formula(self):
        # OpenHFTA compute_fom: 10*log10(sum(lin(pattern at 1..35 deg) * p)), p as fractions
        rng = np.random.default_rng(1)
        pattern = rng.uniform(-10, 15, len(ANGLES))
        pct = rng.uniform(0, 1, 40)
        pct[34:] = 0
        pct = pct / pct.sum() * 100
        s = sum(10 ** (pattern[int(np.argmin(abs(ANGLES - a)))] / 10) * pct[a - 1] / 100 for a in range(1, 35))
        fom, _ = aoa.figure_of_merit(pattern, ANGLES, pct)
        self.assertAlmostEqual(fom, 10 * math.log10(s), places=9)

    def test_share_above_range_is_reported(self):
        pct = np.zeros(40)
        pct[[9, 37]] = [60, 40]
        _, used = aoa.figure_of_merit(np.zeros(len(ANGLES)), ANGLES, pct)
        self.assertAlmostEqual(used, 60.0)


@unittest.skipUnless(aoa.available(), "no arrival-angle grid")
class Grid(unittest.TestCase):
    def test_distribution_is_normalized(self):
        for lat, lon, reg in [(32.8, -96.8, "EU"), (51.5, -0.1, "US"), (-33.9, 151.2, "JA")]:
            p = aoa.distribution(lat, lon, reg, "20m")
            if p is None:
                continue
            self.assertAlmostEqual(float(p.sum()), 100.0, places=6)
            self.assertTrue((p >= 0).all())

    def test_auto_region_follows_the_beam(self):
        self.assertEqual(aoa.auto_region(32.8, -96.8, 45), "EU")
        self.assertEqual(aoa.auto_region(32.8, -96.8, 330), "JA")
        self.assertIsNone(aoa.auto_region(32.8, -96.8, 190))


class QuickAim(unittest.TestCase):
    def test_each_button_answers_for_the_place_it_aims_at(self):
        big_spring = {h["name"]: h for h in model.headings(32.23366, -101.48897)}
        regions = {r["id"]: r for r in aoa.regions_from(32.23366, -101.48897)}
        for name in ("EU", "JA", "OC", "SA", "AF"):
            self.assertEqual(big_spring[name]["region"], name)
            off = abs((big_spring[name]["deg"] - regions[name]["deg"] + 180) % 360 - 180)
            self.assertLessEqual(off, 10, name)
        self.assertEqual(big_spring["AF"]["deg"], regions["AF"]["deg"])

    def test_no_region_when_the_station_is_in_it(self):
        self.assertEqual({h["name"]: h for h in model.headings(32.23366, -101.48897)}["NA"]["region"], "none")
        frankfurt = {h["name"]: h["region"] for h in model.headings(50.1, 8.7)}
        self.assertEqual(frankfurt["EU"], "none")
        self.assertIsNone(aoa.pick_region(32.23366, -101.48897, 108, "none"))
        self.assertEqual(aoa.pick_region(32.23366, -101.48897, 38), "EU")
        self.assertEqual(frankfurt["NA"], "US")


if __name__ == "__main__":
    unittest.main()
