"""Regression checks for model provenance, profile integrity and input handling."""
import os
import unittest
from unittest.mock import patch
import numpy as np
from pydantic import ValidationError
from fastapi import HTTPException
os.environ.setdefault("ENABLE_VERTICALS", "1")  # verticals are hidden in the app but still tested
import engine  # noqa: E402
import server  # noqa: E402
import terrain  # noqa: E402
from terrain_lab import model  # noqa: E402


class PlanningChecks(unittest.TestCase):
    def flat_request(self, **changes):
        values = dict(ant="dipole", band="20m", h_ft=35,
                      profile_text="meters\n" + "\n".join(f"{d} 100" for d in range(0, 4411, 30)))
        values.update(changes)
        return server.Settings(**values)

    def test_core_is_preserved(self):
        req = self.flat_request()
        result = server.analyze(req)
        d, h = terrain.parse_pro(req.profile_text)
        original = engine.pattern(d * engine.FT_PER_M, h * engine.FT_PER_M,
                                  [35], [1], 14.2, "Dipole", "Average", True)
        np.testing.assert_allclose(result["gain"][:138], np.round(original[:138], 2), atol=0.011)
        self.assertEqual(len(result["angles"]), 360)
        self.assertEqual(result["angles"][-1], 90)
        self.assertEqual(result["model"]["core_max_deg"], 34.5)
        self.assertLessEqual(result["summary"]["peak"][1], 34.5)
        self.assertEqual(result["selected"][-1]["method"], "experimental")

    def test_page_is_never_reused_without_asking(self):
        self.assertEqual(server.index().headers["cache-control"], "no-cache")

    def test_flat_terrain_equals_reference(self):
        for ant in ["dipole", "3el", "v_qw", "v_gp"]:
            r = server.analyze(self.flat_request(ant=ant))
            np.testing.assert_allclose(r["gain"], r["flat"], atol=0.011)

    def test_four_antenna_stack(self):
        heights, phases = server._antenna(server.Settings(n=4, h_ft=140))
        self.assertEqual(heights, [35, 70, 105, 140])
        self.assertEqual(phases, [1] * 4)
        r = server.analyze(self.flat_request(n=4, h_ft=140))
        self.assertEqual(len(r["heights_ft"]), 4)

    def test_long_profile_keeps_far_end(self):
        text = "meters\n" + "\n".join(f"{i * 10} {100 + i}" for i in range(500))
        d, h = terrain.parse_pro(text)
        self.assertEqual(len(d), 500)                      # parsed at full density
        r = server.analyze(self.flat_request(profile_text=text))
        self.assertLessEqual(len(r["profile"]["d_m"]), 148)  # what the engine got
        self.assertEqual(r["profile"]["d_m"][-1], 4990)
        self.assertEqual(r["profile"]["h_m"][-1], 599)
        self.assertEqual(len(r["profile_source"]["d_m"]), 500)

    def test_narrow_ridge_survives_reduction(self):
        """The audit's stress case: a 30 m ridge one sample wide in a 1 m profile keeps its horizon."""
        from terrain_lab import profiles
        d = np.arange(0, 4401, 1.0)
        h = np.full(len(d), 100.0)
        h[107] = 130.0
        z = 35 / engine.FT_PER_M
        rd, rh, st = profiles.reduce_profile(d, h, 148, [z])
        self.assertLessEqual(len(rd), 148)
        self.assertEqual((rd[0], rd[-1]), (0.0, 4400.0))
        self.assertIn(107.0, rd)
        self.assertAlmostEqual(profiles.horizon_deg(rd, rh, z), profiles.horizon_deg(d, h, z), places=6)
        self.assertAlmostEqual(profiles.horizon_deg(d, h, z), 10.24, places=2)
        self.assertLess(st["max_error_m"], 0.05)
        text = "meters\n" + "\n".join(f"{x:.0f} {y:.0f}" for x, y in zip(d, h))
        r = server.analyze(self.flat_request(profile_text=text))
        self.assertAlmostEqual(r["reduction"]["horizon_engine_deg"], r["reduction"]["horizon_source_deg"], places=2)
        self.assertAlmostEqual(r["summary"]["horizon_deg"], 10.2, places=1)

    def test_reduction_keeps_each_antenna_horizon_and_slope_breaks(self):
        from terrain_lab import profiles
        d = np.arange(0, 10001, 5.0)
        h = 100 + np.where(d < 3000, -0.02 * d, -60 + 0.05 * (d - 3000))   # valley floor at 3 km, then a climb
        h = h + 12 * np.exp(-((d - 800) / 6) ** 2)                            # a narrow hump near the tower
        zs = [10.0, 40.0]
        rd, rh, st = profiles.reduce_profile(d, h, 148, zs)
        self.assertLessEqual(len(rd), 148)
        for z in zs:
            self.assertAlmostEqual(profiles.horizon_deg(rd, rh, z), profiles.horizon_deg(d, h, z), places=6)
        self.assertIn(3000.0, rd)                     # the slope break
        self.assertLess(st["max_error_m"], 0.5)

    def test_setback_keeps_far_obstruction_and_shares_geometry(self):
        """The audit's setback bug: a full 148-point profile plus a setback used to drop the last point."""
        d = np.linspace(0, 4400, 148)
        h = np.full(148, 100.0)
        h[-1] = 400.0                                  # a distant obstruction in the very last sample
        text = "meters\n" + "\n".join(f"{x:.3f} {y:.3f}" for x, y in zip(d, h))
        move_ft = 100.0
        captured = {}
        real_core = engine._core

        def recording(*args):
            captured.setdefault("dist_ft", np.ctypeslib.as_array(args[0], shape=(151,)).copy())
            captured.setdefault("hgt_ft", np.ctypeslib.as_array(args[1], shape=(151,)).copy())
            return real_core()(*args)

        model._full.cache_clear()
        model._pattern.cache_clear()
        with patch.object(engine, "_core", lambda: recording):
            r = server.analyze(self.flat_request(profile_text=text, move_ft=move_ft))
        sent = captured["dist_ft"][captured["dist_ft"] > 0]
        self.assertAlmostEqual(sent.max(), 4400 * engine.FT_PER_M + move_ft, places=1)   # far end kept
        # core arrays are 0:150 with the profile from index 1, so the last point is at len(sent) + 1
        self.assertAlmostEqual(captured["hgt_ft"][len(sent) + 1], 400 * engine.FT_PER_M, places=1)
        self.assertLessEqual(len(sent) + 1, 148)       # tower point + profile within the budget
        # the returned profile (used by the continuation, horizon readout and .PRO export) is the same geometry
        self.assertEqual(len(r["profile"]["d_m"]), len(sent) + 1)
        self.assertAlmostEqual(r["profile"]["d_m"][-1], 4400 + move_ft / engine.FT_PER_M, places=1)
        self.assertEqual(r["profile"]["h_m"][-1], 400.0)
        self.assertEqual(r["profile"]["d_m"][0], 0.0)
        self.assertAlmostEqual(r["profile"]["d_m"][1], move_ft / engine.FT_PER_M, places=1)

    def test_engine_refuses_oversized_profile(self):
        with self.assertRaises(ValueError):
            engine.pattern(np.arange(149) * 100.0, np.zeros(149), [35], [1], 14.2)

    def test_headerless_profile_keeps_first_row(self):
        d, _ = terrain.parse_pro("0 100\n30 101\n60 99")
        self.assertEqual(d[0], 0)

    def test_invalid_profile(self):
        for text in ["", "meters\n0 nan\n30 10\n60 20", "meters\n0 10\n30 20\n20 30"]:
            with self.assertRaises(ValueError):
                terrain.parse_pro(text)

    def test_invalid_settings(self):
        for value in [dict(lat=91), dict(h_ft=float("nan")), dict(n=5), dict(low=(10, 1)), dict(dist_km=100)]:
            with self.assertRaises(ValidationError):
                server.Settings(**value)
        for custom in ["nan", "-20", "3000", "0"]:
            with self.assertRaises(HTTPException):
                server._antenna(server.Settings(custom=custom))

    def test_high_angle_peak_is_reported_and_flagged(self):
        g = np.full(360, -10.)
        g[11] = 8
        g[239] = 25
        with patch.object(model, "_full", return_value=(g, g, dict(kind="horizontal", note="", used_ft=None))):
            r = server.analyze(self.flat_request())
        self.assertEqual(r["summary"]["peak"], [25.0, 60.0])
        self.assertTrue(r["summary"]["peak_estimate"])
        self.assertFalse(r["summary"]["peak_at_edge"])

    def test_core_peak_is_not_flagged(self):
        g = np.full(360, -10.)
        g[11] = 8
        with patch.object(model, "_full", return_value=(g, g, dict(kind="horizontal", note="", used_ft=None))):
            r = server.analyze(self.flat_request())
        self.assertEqual(r["summary"]["peak"], [8.0, 3.0])
        self.assertFalse(r["summary"]["peak_estimate"])

    def test_core_and_full_peaks_are_separate(self):
        g = np.full(360, -10.)
        g[11] = 8          # 3 deg, OpenHFTA range
        g[239] = 25        # 60 deg, continuation
        with patch.object(model, "_full", return_value=(g, g, dict(kind="horizontal", note="", used_ft=None))):
            r = server.analyze(self.flat_request())
        s = r["summary"]
        self.assertEqual((s["core_peak"]["dbi"], s["core_peak"]["deg"], s["core_peak"]["method"]), (8.0, 3.0, "OpenHFTA"))
        self.assertEqual((s["full_peak"]["dbi"], s["full_peak"]["deg"], s["full_peak"]["method"]), (25.0, 60.0, "continuation"))
        # the higher estimate above 34.5 deg must not knock the core lobe out of the lobe list
        self.assertIn((8.0, 3.0, "OpenHFTA"), [tuple(x) for x in r["lobes"]["terrain"]])

    def test_core_peak_at_range_edge_is_flagged(self):
        r = server.analyze(self.flat_request(band="40m"))     # flat ground, 35 ft on 40m: rises toward 90 deg
        s = r["summary"]
        self.assertEqual(s["core_flat_peak"]["deg"], 34.5)
        self.assertTrue(s["core_flat_peak"]["at_edge"])
        self.assertEqual(s["full_flat_peak"]["method"], "continuation")
        self.assertGreater(s["full_flat_peak"]["deg"], 34.5)

    def test_window_metrics_are_named_and_reproduce_audit_values(self):
        """The audit's two-ridge case: mean dB difference -2.83 dB, average-power ratio -0.21 dB over 1-10 deg."""
        d = np.linspace(0, 4400, 148)
        h = 100 + 35 * np.exp(-((d - 300) / 70) ** 2) + 45 * np.exp(-((d - 1300) / 110) ** 2)
        text = "meters\n" + "\n".join(f"{x:.3f} {y:.3f}" for x, y in zip(d, h))
        m = server.analyze(self.flat_request(profile_text=text))["summary"]["metrics"]
        self.assertAlmostEqual(m["low"]["mean_db_diff"], -2.83, places=2)
        self.assertAlmostEqual(m["low"]["power_ratio_db"], -0.21, places=2)
        self.assertEqual(m["low"]["method"], "OpenHFTA")
        self.assertEqual(m["high"]["method"], "OpenHFTA")
        self.assertIn("no arrival-angle", m["definitions"]["weighting"])

    def test_exact_frequency(self):
        preset = server.analyze(self.flat_request())
        exact = server.analyze(self.flat_request(mhz=14.074))
        self.assertEqual(preset["freq"], 14.2)
        self.assertEqual(exact["freq"], 14.074)
        self.assertNotEqual(preset["gain"], exact["gain"])           # the calculation really used it
        with self.assertRaises(model.InputError):
            model.analyze(model.Request.from_dict(self.flat_request(mhz=7.1).model_dump()))   # 7.1 is not in 20m
        with self.assertRaises(HTTPException):
            server.analyze(self.flat_request(band="40m", mhz=7.35))  # just past the 40m edge
        with self.assertRaises(ValidationError):
            server.Settings(mhz=50.0)                                 # outside the app's 1.8-30 MHz range
        bi = server.model.options()["band_info"]["17m"]
        self.assertEqual((bi["min_mhz"], bi["max_mhz"], bi["preset_mhz"]), (18.068, 18.168, 18.1))


    def test_high_angle_model_matches_flat_two_ray(self):
        import highangle, rays
        d = np.arange(0, 4410, 30.0)
        flat = np.zeros(len(d))
        m = highangle._model_db(d, flat, [35, 70], [1, 1], 14.2, None, 13.0, 0.005)
        z = [35 / engine.FT_PER_M, 70 / engine.FT_PER_M]
        ref = 20 * np.log10(np.abs(rays.flat_field(z, [1, 1], 14.2, 13.0, 0.005, "h", highangle._elem(None), highangle.FULL)))
        np.testing.assert_allclose(m, ref, atol=1e-6)

    def test_high_angle_curve_has_no_jumps(self):
        """Above 34.5° no adjacent 0.25° steps jump by more than 1.5 dB (Texas and Big Spring, all bands)."""
        A = server.ANGLES
        hi = A > 34.5
        for lat, lon in [(32.23338, -101.48916), (32.23311, -101.4903)]:
            for band in server.BANDS:
                for h in (20, 40, 60, 80, 100):
                    try:
                        r = server.analyze(server.Settings(lat=lat, lon=lon, brg=38, ant="dipole", band=band, h_ft=h))
                    except HTTPException as e:
                        self.skipTest(f"terrain unavailable: {e.detail}")
                    g, f = np.array(r["gain"]), np.array(r["flat"])
                    steps = np.abs(np.diff(g[np.where(hi)[0][0] - 1:]))
                    self.assertLessEqual(steps.max(), 1.5, (lat, band, h))
                    top = A >= 60
                    self.assertLessEqual(np.abs(g[top] - f[top]).max(), 20.0, (lat, band, h))


if __name__ == "__main__":
    unittest.main(verbosity=2)
