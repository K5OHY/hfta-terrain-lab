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


@unittest.skipUnless(aoa._grid(True) is not None, "no long path grid")
class LongPath(unittest.TestCase):
    HERE = (32.23366, -101.48897)

    def test_goes_the_other_way_around(self):
        short = {r["id"]: r for r in aoa.regions_from(*self.HERE)}
        for r in aoa.regions_from(*self.HERE, long_path=True):
            self.assertEqual((r["deg"] - short[r["id"]]["deg"]) % 360, 180)
            self.assertAlmostEqual(r["km"] + short[r["id"]]["km"], 40030, delta=2)
        self.assertEqual(aoa.auto_region(*self.HERE, 67, long_path=True), "OC")
        self.assertNotEqual(aoa.auto_region(*self.HERE, 67), "OC")

    def test_score_uses_long_path_angles(self):
        flat = np.zeros(len(ANGLES))
        a = aoa.report(*self.HERE, 247, "20m", flat, flat, ANGLES, "OC")
        b = aoa.report(*self.HERE, 67, "20m", flat, flat, ANGLES, "OC", long_path=True)
        self.assertEqual(b["region_name"], "Australia / Pacific (long path)")
        self.assertEqual((a["off_beam_deg"] < 5, b["off_beam_deg"] < 5), (True, True))
        self.assertNotEqual(a["pct"], b["pct"])

    def test_covers_the_same_places_as_the_short_path(self):
        np.testing.assert_array_equal(aoa._grid()["have"], aoa._grid(True)["have"])


@unittest.skipUnless(aoa.available(), "no arrival-angle grid")
class Islands(unittest.TestCase):
    def test_small_islands_have_scores(self):
        for name, spot in {"Maui": (20.743, -156.237), "Kauai": (22.05, -159.5), "Guam": (13.45, 144.8), "Tahiti": (-17.6, -149.5)}.items():
            for long_path in (False, True):
                for reg in ("US", "EU"):
                    self.assertIsNotNone(aoa.distribution(*spot, reg, "20m", long_path), (name, reg, long_path))

    def test_inside_a_region_has_no_direction_to_it(self):
        flat = np.zeros(len(ANGLES))
        self.assertIsNone(aoa.report(32.23, -101.49, 60, "20m", flat, flat, ANGLES, "US")["off_beam_deg"])
        self.assertEqual(aoa.report(32.23, -101.49, 90, "20m", flat, flat, ANGLES, "EU")["off_beam_deg"] > 20, True)


class QuickAim(unittest.TestCase):
    def test_each_button_answers_for_the_place_it_aims_at(self):
        big_spring = {h["name"]: h for h in model.headings(32.23366, -101.48897)}
        regions = {r["id"]: r for r in aoa.regions_from(32.23366, -101.48897)}
        for name in ("EU", "JA", "OC", "SA", "AF"):
            self.assertEqual(big_spring[name]["region"], name)
            off = abs((big_spring[name]["deg"] - regions[name]["deg"] + 180) % 360 - 180)
            self.assertLessEqual(off, 10, name)
        self.assertEqual(big_spring["AF"]["deg"], regions["AF"]["deg"])

    def test_a_station_inside_a_region_still_gets_its_score(self):
        midland, flat = (32.0, -102.08), np.zeros(len(ANGLES))
        na = {h["name"]: h for h in model.headings(*midland)}["NA"]
        self.assertEqual(na["region"], "US")
        got = aoa.report(*midland, na["deg"], "20m", flat, flat, ANGLES, na["region"])
        self.assertIsNotNone(got["fom_delta_db"])
        self.assertTrue(got["near"])
        self.assertFalse(aoa.report(*midland, 38, "20m", flat, flat, ANGLES, "EU")["near"])
        long_way = aoa.report(*midland, 204, "20m", flat, flat, ANGLES, "US", True)
        self.assertNotIn("pct", long_way)
        self.assertIn("no long-path score", long_way["note"])

    def test_no_region_for_areas_without_statistics(self):
        for spot in ((32.23366, -101.48897), (50.1, 8.7)):
            self.assertEqual({h["name"]: h["region"] for h in model.headings(*spot)}["Carib"], "none")
        tokyo = {h["name"]: h["region"] for h in model.headings(35.7, 139.7)}
        self.assertEqual((tokyo["JA"], tokyo["AS"]), ("JA", "none"))   # Japan's own angles don't stand in for Beijing
        frankfurt = {h["name"]: h["region"] for h in model.headings(50.1, 8.7)}
        self.assertEqual(frankfurt["EU"], "EU")
        self.assertIsNone(aoa.pick_region(32.23366, -101.48897, 108, "none"))
        self.assertEqual(aoa.pick_region(32.23366, -101.48897, 38), "EU")
        self.assertEqual(frankfurt["NA"], "US")


if __name__ == "__main__":
    unittest.main()
