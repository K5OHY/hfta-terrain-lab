"""Station plan (one height for many bands and regions) and the 1 ft height check. No network needed."""
import unittest
from unittest.mock import patch

import numpy as np

from terrain_lab import engine, model

try:
    engine._find_lib()
    HAVE_ENGINE = True
except FileNotFoundError:
    HAVE_ENGINE = False

D = np.arange(0, 4411, 30.0)


def fake_profile(lat, lon, brg, length_m):
    """Falls away to the northeast, rises everywhere else."""
    h = 200 + (-0.02 if brg < 90 else 0.02) * np.minimum(D, 1500)
    return D, h, "test", {"source": "test", "fallback_reason": None}


@unittest.skipUnless(HAVE_ENGINE, "OpenHFTA core library not built")
class StationPlan(unittest.TestCase):
    def setUp(self):
        p = patch.object(model, "_profile", fake_profile)
        p.start()
        self.addCleanup(p.stop)
        self.r = model.Request(lat=41.4, lon=-73.4, ant="3el", band="20m", h_ft=70)

    def test_scores_match_the_single_path_result(self):
        q = model.plan_station(self.r, ["10m", "20m"], ["JA", "EU"])
        self.assertEqual([(p["band"], p["region"]) for p in q["paths"]],
                         [("20m", "EU"), ("20m", "JA"), ("10m", "EU"), ("10m", "JA")])   # grouped by band
        for j, p in enumerate(q["paths"]):
            for h in (30, q["pick_ft"]):
                one = model.analyze(model.Request(lat=41.4, lon=-73.4, ant="3el", band=p["band"], h_ft=h,
                                                  brg=p["deg"], region=p["region"]))["aoa"]
                row = next(x for x in q["rows"] if x["top_ft"] == h)
                self.assertAlmostEqual(row["fom_dbi"][j], one["fom_terrain_dbi"], delta=0.06)
            self.assertAlmostEqual(p["terrain_vs_flat_db"], one["fom_delta_db"], delta=0.06)

    def test_pick_is_the_lowest_height_close_to_the_best(self):
        q = model.plan_station(self.r, ["20m", "15m"], ["EU", "SA"])
        avg = {x["top_ft"]: x["avg_loss_db"] for x in q["rows"]}
        self.assertEqual(avg[q["best_ft"]], min(avg.values()))
        close = [h for h, v in avg.items() if v <= min(avg.values()) + q["close_db"]]
        self.assertEqual(q["pick_ft"], min(close))

    def test_stack_keeps_its_proportions(self):
        r = model.Request(lat=41.4, lon=-73.4, ant="3el", band="20m", custom="35 70")
        self.assertEqual(model.plan_station(r, ["20m"], ["EU"])["stack_ratio"], [0.5, 1.0])

    def test_bad_input(self):
        for bands, regions, kw in (([], ["EU"], {}), (["20m"], ["XX"], {}), (["20m"], ["EU"], {"max_ft": 500}),
                                   (list(model.BANDS), list(model.aoa.REGION_NAMES), {})):
            with self.assertRaises(model.InputError):
                model.plan_station(self.r, bands, regions, **kw)
        with self.assertRaises(model.Cancelled):
            model.plan_station(self.r, ["20m"], ["EU"], should_stop=lambda: True)


@unittest.skipUnless(HAVE_ENGINE, "OpenHFTA core library not built")
class OneFootCheck(unittest.TestCase):
    TEXT = "meters\n" + "".join(f"{d:.0f} 100\n" for d in D)

    def test_neighbors_are_listed_and_agree_on_flat_ground(self):
        s = model.sensitivity(model.Request(profile_text=self.TEXT, ant="3el", band="20m", h_ft=70))
        self.assertLessEqual({"Antenna 1 ft lower", "Antenna 1 ft higher"}, {x["label"] for x in s["rows"]})
        self.assertIsNone(s["odd_height_db"])

    def test_an_odd_height_is_flagged(self):
        real = model._full

        def glitch(d, h, heights, *a):
            g, f, info = real(d, h, heights, *a)
            return (g - 2 if heights == (70,) else g), f, info
        with patch.object(model, "_full", glitch):
            s = model.sensitivity(model.Request(profile_text=self.TEXT, ant="3el", band="20m", h_ft=70))
        self.assertAlmostEqual(s["odd_height_db"], -2, delta=0.3)


if __name__ == "__main__":
    unittest.main()
