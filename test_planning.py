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
        self.assertEqual(len(d), 148)
        self.assertEqual(d[-1], 4990)
        self.assertEqual(h[-1], 599)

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
