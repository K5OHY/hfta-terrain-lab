"""The experimental vertical: the wave model against exact and full solutions, the water finder, and what the API accepts."""
import unittest
import unittest.mock

import numpy as np

import server
from terrain_lab import engine, model, vertical, wave

F = 14.2
AVG = wave.impedance(F, *engine.SOIL_TYPES["Average"])
SALT = wave.impedance(F, *engine.SOIL_TYPES["Salt water"])
Z, W = vertical.source(4, F)
A = np.array([.25, 1, 2, 3, 5, 7, 10, 15, 20, 25, 30, 35.0])


def db(x):
    return 20 * np.log10(np.abs(x))


def change(d, g, soil=lambda x: np.full(len(x), AVG), f=F, z=Z, w=W):
    return db(wave.field(d, g, z, w, f, soil, A)) - db(wave.flat_field(z, w, f, AVG, A))


class WaveModel(unittest.TestCase):
    def test_level_ground_is_the_two_ray_formula(self):
        for soil in ("Very poor", "Average", "Very good", "Salt water"):
            for f in (7.1, 14.2, 28.4):
                s = wave.impedance(f, *engine.SOIL_TYPES[soil])
                z, w = vertical.source(4, f)
                got = db(wave.field([0, 4400], [0, 0], z, w, f, lambda x: np.full(len(x), s), A))
                np.testing.assert_allclose(got, db(wave.flat_field(z, w, f, s, A)), atol=0.15)

    def test_round_hill_on_a_mirror(self):
        """A half-round hill 25 m high, 120 m out on perfect ground: exact (cylinder series with its image), from scipy."""
        t = np.linspace(np.pi, 0, 200)
        d = np.concatenate([[0], 120 + 25 * np.cos(t), [400]])
        g = np.concatenate([[0], 25 * np.sin(t), [0]])
        got = db(wave.field(d, g, Z, W, F, lambda x: np.zeros(len(x)), A)) - db(wave.flat_field(Z, W, F, 0, A))
        np.testing.assert_allclose(got, HILL_EXACT, atol=0.8)

    def test_against_the_full_solution(self):
        """Numbers from tools/verticalcheck/mom.py (cpw=12)."""
        for name, (d, g) in SHAPES.items():
            np.testing.assert_allclose(change(d, g), FULL[name], atol=0.35, err_msg=name)
        shore = lambda x: np.where(x >= 100, SALT, AVG)
        np.testing.assert_allclose(change([0, 100, 2000], [0, 0, 0], shore), FULL["shore"], atol=0.35)

    def test_profile_that_ends_on_a_mountain_stays_finite(self):
        """Points far below the level ground past the end once made the sums blow up to hundreds of dB."""
        got = change([0, 1000, 2400], [0, -100, 900], f=28.4, z=vertical.source(4, 28.4)[0], w=vertical.source(4, 28.4)[1])
        self.assertLess(got.max(), 10)
        self.assertLess(got[:5].max(), -5)       # the mountain is in the way


class Water(unittest.TestCase):
    D = np.arange(0, 4401, 30.0)

    def test_sea_off_galveston(self):
        h = np.where(self.D < 100, 2.0, -0.52)
        (a, b), = vertical.find_water(29.2736, -94.813, 150, self.D, h)
        self.assertAlmostEqual(a, 105, delta=1)
        self.assertEqual(b, float("inf"))

    def test_shallows_are_water_and_get_a_level_surface(self):
        h = np.where(self.D < 100, 5.0, np.where(self.D < 1000, -3 - self.D / 500, 0.0))
        water = vertical.find_water(41.858, -69.952, 90, self.D, h)
        self.assertEqual(len(water), 1)
        self.assertLess(water[0][0], 130)
        self.assertGreaterEqual(vertical.on_water(self.D, h, water)[self.D > 110].min(), -1)

    def test_inland_is_never_water(self):
        self.assertEqual(vertical.find_water(32.2, -101.5, 45, self.D, np.zeros(len(self.D))), ())
        self.assertEqual(vertical.find_water(36.24, -116.82, 0, self.D, np.full(len(self.D), -80.0)), ())    # Death Valley

    def test_low_beach_and_marsh_stay_land(self):
        h = 0.6 + 0.3 * np.sin(self.D / 70)
        self.assertEqual(vertical.find_water(29.2736, -94.813, 150, self.D, h), ())


class Api(unittest.TestCase):
    def ask(self, **changes):
        flat = "meters\n" + "\n".join(f"{d} 100" for d in range(0, 4411, 30))
        return server.analyze(server.Settings(**{"ant": "vert", "band": "20m", "profile_text": flat, **changes}))

    def test_level_ground_gives_antenna_bench_numbers(self):
        for soil, key in vertical.SOILS.items():
            for base, n in ((0, 4), (0, 32), (4, 2), (8, 8)):
                r = self.ask(soil=soil, base_ft=base, radials=n)
                nec = vertical.DATA["gain"]["20m"][key][str(base)][str(n)]
                for angle in (4, 10, 20, 30):
                    self.assertAlmostEqual(r["gain"][r["angles"].index(angle)], nec[angle // 2], delta=0.25)
        self.assertEqual(r["kind"], "vertical")
        self.assertTrue(r["model"]["experimental"])
        self.assertNotIn("aoa", r)

    def test_only_what_there_are_numbers_for(self):
        for bad in ({"band": "80m"}, {"soil": "sandy-dry"}, {"base_ft": 20}, {"radials": 3}):
            with self.assertRaises(server.HTTPException) as e:
                self.ask(**bad)
            self.assertEqual(e.exception.status_code, 400)

    def test_any_ground_constants(self):
        flat = (np.arange(0, 4411, 30.0), np.zeros(148), "test", {})
        ask = lambda **k: model.analyze(model.Request(ant="vert", lat=39.0, lon=-98.0, **k))
        with unittest.mock.patch.object(model, "_profile", return_value=flat):
            named = ask(soil="average")
            same = ask(soil="usda", eps=13, sigma_ms=5)
            np.testing.assert_allclose(same["gain"], named["gain"], atol=1e-6)
            self.assertEqual(same["soil"], "USDA estimate")
            good, mid = ask(soil="very-good"), ask(soil="usda", eps=16, sigma_ms=12)
            at = named["angles"].index(5)
            self.assertTrue(named["gain"][at] < mid["gain"][at] < good["gain"][at])
            self.assertTrue(any("poorer" in w for w in ask(soil="usda", eps=3.6, sigma_ms=.3)["warnings"]))
            for bad in ({}, {"eps": 13}, {"eps": 0, "sigma_ms": 5}, {"eps": float("nan"), "sigma_ms": 5}):
                with self.assertRaises(model.InputError):
                    ask(soil="usda", **bad)
            with self.assertRaises(model.InputError):
                model.analyze(model.Request(ant="dipole", lat=39.0, lon=-98.0, soil="usda", eps=13, sigma_ms=5))

    def test_pseudo_brewster_angle(self):
        """Loss-free soil has the textbook angle, 90 - atan(sqrt(eps)); better soil lowers it."""
        self.assertAlmostEqual(vertical.pseudo_brewster((9.0, 0.0), F), 90 - np.degrees(np.arctan(3)), delta=.1)
        angles = [vertical.pseudo_brewster(s, F) for s in ("very-poor", "average", "very-good", "salt-water")]
        self.assertEqual(angles, sorted(angles, reverse=True))
        self.assertLess(angles[-1], 1)

    def test_every_direction_uses_the_low_angles(self):
        flat = (np.arange(0, 4411, 30.0), np.zeros(148), "test", {})
        with unittest.mock.patch.object(model, "_profile", return_value=flat), unittest.mock.patch.object(model.terrain, "prefetch_area"):
            s = model.sweep(model.Request(ant="vert", lat=39.0, lon=-98.0), 45)
        self.assertEqual(s["dx"][0], {"region": None, "low_deg": [1.0, 10.0], "delta_db": 0.0})
        self.assertEqual(s["score"], [None] * 8)

    def test_options_say_what_can_be_picked(self):
        v = model.options()["vertical"]
        self.assertEqual(v["bases_ft"], [0, 1, 4, 8])
        self.assertIn("20m", v["bands"])


SHAPES = {"hill": ([0, 300, 450, 600, 2000], [0, 0, 40, 0, 0]), "downhill": ([0, 300, 2000], [0, -42, -42]),
          "uphill": ([0, 300, 2000], [0, 26, 26]), "bluff": ([0, 30, 90, 2000], [0, 0, -30, -30])}
HILL_EXACT = [-3.88, -3.97, -4.23, -4.68, -6.18, -8.52, -10.34, -2.89, 0.46, 0.03, 0.39, 1.34]
FULL = {
    "hill": [-0.45, -0.49, -0.65, -0.90, -1.59, -2.14, -1.56, 0.47, 0.12, -0.14, 0.10, 0.09],
    "downhill": [8.87, 8.78, 8.50, 8.03, 6.57, 4.62, 2.07, 1.00, 0.37, -0.17, -0.53, -0.71],
    "uphill": [-5.47, -5.44, -5.37, -5.26, -4.92, -4.44, -3.53, -1.93, -0.83, -0.31, 0.01, 0.25],
    "bluff": [6.67, 6.62, 6.46, 6.19, 5.33, 4.13, 2.10, 0.50, -0.01, -0.36, 0.73, 0.58],
    "shore": [18.51, 14.10, 10.49, 8.12, 5.05, 3.01, 0.88, -1.20, -1.41, -0.36, 0.52, 0.43],
}


if __name__ == "__main__":
    unittest.main()
