"""Terrain acquisition safeguards: deadlines, fallback reasons, cache integrity, cancellation, provenance.

None of these tests need the network: USGS and AWS calls are replaced with fakes.
"""
import io
import struct
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PIL import Image

from terrain_lab import canada_files, engine, model, terrain, usgs_files


class FailingUSGS:
    """requests.get stand-in: USGS calls hang briefly and fail; anything else is unexpected."""

    def __init__(self):
        self.calls = 0

    def __call__(self, url, *a, **kw):
        self.calls += 1
        if "nationalmap.gov" in url or "prd-tnm" in url:
            time.sleep(min(0.3, kw.get("timeout", 1)))
            raise ConnectionError("HTTP 502 from the service")
        raise AssertionError(f"unexpected network call to {url}")


class TerrainPipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p_cache = patch.object(terrain, "DEP_CACHE", Path(self.tmp.name))
        self.p_cache.start()
        terrain._cached_block.cache_clear()
        terrain._dep_down_until = terrain._canada_down_until = 0.0

    def tearDown(self):
        self.p_cache.stop()
        terrain._cached_block.cache_clear()
        terrain._dep_down_until = terrain._canada_down_until = 0.0
        self.tmp.cleanup()

    def test_usgs_failure_falls_back_within_deadline_with_reason(self):
        fake = FailingUSGS()
        with patch.object(terrain.requests, "get", fake), patch.object(terrain, "elevation", lambda lat, lon: 123.0):
            t = time.monotonic()
            d, h, prov = terrain.profile_with_provenance(44.123, -110.456, 90, 900, 30, deadline_s=2.0)
            took = time.monotonic() - t
        self.assertLess(took, 4.0)
        self.assertEqual(prov["source"], terrain.SOURCE_AWS)
        self.assertIn("USGS 3DEP didn't answer within 2 s", prov["fallback_reason"])
        self.assertTrue(np.all(h == 123.0))
        # the circuit breaker now skips USGS immediately, so a sweep can't wait 20 s per heading
        fake.calls = 0
        with patch.object(terrain.requests, "get", fake), patch.object(terrain, "elevation", lambda lat, lon: 1.0):
            t = time.monotonic()
            _, _, prov2 = terrain.profile_with_provenance(44.123, -110.456, 180, 900, 30, deadline_s=2.0)
            self.assertLess(time.monotonic() - t, 0.5)
        self.assertEqual(fake.calls, 0)
        self.assertIn("timed out in the last", prov2["fallback_reason"])

    def test_blocks_come_from_usgs_files_first(self):
        """A made-up one-degree file, served by range requests, ends up in the right place on the 1″ grid."""
        ty, tx = np.mgrid[0:512, 0:512]
        heights = lambda col, row: (col * 0.25 + row * 0.5).astype(np.float32)   # by position in the file
        tiles = []
        for r in range(8):
            for c in range(8):
                buf = io.BytesIO()
                Image.fromarray(heights(tx + 512 * c, ty + 512 * r)).save(
                    buf, "TIFF", compression="tiff_lzw", tiffinfo={317: 3, 278: 512})
                im = Image.open(io.BytesIO(buf.getvalue()))
                at, size = im.tag_v2[273][0], im.tag_v2[279][0]
                tiles.append(buf.getvalue()[at:at + size])
        tags = [(256, 3, 1, 3612), (257, 3, 1, 3612), (258, 3, 1, 32), (259, 3, 1, 5), (277, 3, 1, 1), (317, 3, 1, 3),
                (322, 3, 1, 512), (323, 3, 1, 512), (324, 4, 64, 1000), (325, 4, 64, 1300), (339, 3, 1, 3),
                (33550, 12, 3, 1600), (33922, 12, 6, 1700)]
        head = bytearray(usgs_files.HEAD_BYTES)
        struct.pack_into("<4sIH", head, 0, b"II*\0", 8, len(tags))
        for i, t in enumerate(tags):
            struct.pack_into("<HHII", head, 10 + 12 * i, *t)
        offs = np.cumsum([len(head)] + [len(t) for t in tiles])[:-1].tolist()
        struct.pack_into("<64I", head, 1000, *offs)
        struct.pack_into("<64I", head, 1300, *[len(t) for t in tiles])
        struct.pack_into("<3d", head, 1600, 1 / 3600, 1 / 3600, 0)
        struct.pack_into("<6d", head, 1700, 0, 0, 0, -111 - 6 / 3600, 45 + 6 / 3600, 0)
        body = bytes(head) + b"".join(tiles)

        def get(url, headers, timeout):
            self.assertIn("/n45w111/USGS_1_n45w111.tif", url)
            a, b = map(int, headers["Range"].removeprefix("bytes=").split("-"))
            return SimpleNamespace(status_code=206, content=body[a:b + 1], raise_for_status=lambda: None)

        with patch.object(usgs_files, "_index", {}), patch.object(terrain.requests, "get", get):
            _, h, prov = terrain.profile_with_provenance(44.5, -110.5, 0, 900, 30)
        self.assertEqual(prov["source"], terrain.SOURCE_3DEP)
        self.assertIn("seamless files", prov["product"])
        # pixel centres sit half a pixel in; the file starts 6 pixels outside its degree square
        self.assertAlmostEqual(h[0], (1800 + 6 - 0.5) * 0.25 + (1800 + 6 - 0.5) * 0.5, delta=0.01)
        self.assertAlmostEqual(h[-1] - h[0], -900 / 30.887 * 0.5, delta=0.05)

    def _heights(self, canada, usgs):
        """Reads that return one height everywhere, or raise what they're given."""
        def one(v):
            def read(gx, gy, n, timeout):
                if isinstance(v, Exception):
                    raise v
                return np.full((n, n), v, np.float32)
            return read
        return patch.multiple(canada_files, read=one(canada)), patch.multiple(usgs_files, read=one(usgs))

    def test_canada_uses_its_own_map_and_the_us_keeps_usgs(self):
        c, u = self._heights(5, 7)
        with c, u:
            _, h, prov = terrain.profile_with_provenance(51.17, -115.57, 45, 900, 30)      # Banff
            self.assertEqual((set(h), prov["source"]), ({5}, terrain.SOURCE_CANADA))
            _, h, prov = terrain.profile_with_provenance(43.7, -79.4, 45, 900, 30)         # Toronto, inside the old US box
            self.assertEqual((set(h), prov["source"]), ({5}, terrain.SOURCE_CANADA))
            _, h, prov = terrain.profile_with_provenance(44.5, -110.5, 45, 900, 30)        # Yellowstone
            self.assertEqual((set(h), prov["source"]), ({7}, terrain.SOURCE_3DEP))
            _, h, prov = terrain.profile_with_provenance(49.02, -110.0, 180, 4400, 30)     # Alberta, looking into Montana
            self.assertEqual((h[0], h[-1], prov["source"]), (5, 7, terrain.SOURCE_CANADA))
            self.assertIn("USGS", prov["product"])

    def test_canada_off_the_coast_without_usgs(self):
        c, u = self._heights(0, usgs_files.NoFile("none"))
        with c, u:
            _, h, prov = terrain.profile_with_provenance(47.57, -52.7, 90, 4400, 30)       # St. John's, out to sea
        self.assertEqual((set(h), prov["source"]), ({0}, terrain.SOURCE_CANADA))

    def test_canada_failing_does_not_stop_usgs(self):
        c, u = self._heights(terrain.DeadlineExceeded("slow"), 7)
        with c, u, patch.object(terrain, "elevation", lambda lat, lon: 1.0):
            _, _, prov = terrain.profile_with_provenance(51.17, -115.57, 45, 900, 30)
            self.assertEqual(prov["source"], terrain.SOURCE_AWS)
            self.assertIn("Canada's elevation map didn't answer", prov["fallback_reason"])
            _, _, prov = terrain.profile_with_provenance(44.5, -110.5, 45, 900, 30)
        self.assertEqual(prov["source"], terrain.SOURCE_3DEP)

    def test_lambert_grid(self):
        e, n = canada_files._lambert(np.array([49.0, 51.3]), np.array([-95.0, -115.6]))
        np.testing.assert_allclose((e[0], n[0]), (0, 0), atol=1e-6)
        np.testing.assert_allclose((e[1], n[1]), (-1400056.057, 483466.944), atol=0.01)       # from PROJ, EPSG:4617 to EPSG:3979

    def test_damaged_cache_block_is_discarded(self):
        path, _ = terrain._block_paths(1, 2)
        path.write_bytes(b"not a numpy file")
        self.assertIsNone(terrain._load_block(1, 2))
        self.assertFalse(path.exists())
        good = np.zeros((terrain.DEP_N, terrain.DEP_N), dtype=np.float32)
        np.save(path, good)
        self.assertIsNotNone(terrain._load_block(1, 2))
        np.save(path, np.zeros((10, 10), dtype=np.float32))      # wrong shape
        self.assertIsNone(terrain._load_block(1, 2))

    def test_atomic_write_leaves_no_temp_files(self):
        target = Path(self.tmp.name) / "x.bin"
        terrain._atomic_write(target, b"abc")
        self.assertEqual(target.read_bytes(), b"abc")
        self.assertEqual([p.name for p in Path(self.tmp.name).iterdir()], ["x.bin"])

    def test_sweep_stops_when_asked(self):
        r = model.Request(lat=32.23338, lon=-101.48916, brg=38, ant="dipole", band="20m", h_ft=35)
        with patch.object(terrain, "prefetch_area", lambda *a, **k: None):
            with self.assertRaises(model.Cancelled):
                model.sweep(r, 10, should_stop=lambda: True)

    def test_sweep_masks_flat_nulls_and_scores_every_heading(self):
        r = model.Request(lat=32.23338, lon=-101.48916, brg=38, ant="dipole", band="20m", h_ft=35)
        d = np.arange(0, 4400, 30.0)
        hill = 100.0 - d / 40.0                          # tower on a steady slope
        with patch.object(terrain, "prefetch_area", lambda *a, **k: None), \
             patch.object(model, "_profile", lambda *a, **k: (d, hill, "test", {})):
            out = model.sweep(r, 30)
        self.assertEqual(len(out["bearings"]), 12)
        self.assertLessEqual(max(out["angles"]), 35.0)
        self.assertTrue(all(len(row) == len(out["angles"]) for row in out["delta"]))
        self.assertTrue(any(v is None for row in out["delta"] for v in row))      # horizon null hidden
        self.assertTrue(all(x is not None for x in out["dx"]))                       # every heading scored
        self.assertEqual(len(out["relief"][0]), model.SWEEP_RELIEF_BINS)
        self.assertAlmostEqual(out["relief"][0][0], -(d[:8].mean() / 40.0), delta=0.2)
        self.assertTrue({"id", "name", "deg"} <= set(out["regions"][0]))

    def test_results_carry_provenance(self):
        text = "meters\n" + "\n".join(f"{i * 30} 100" for i in range(148))
        res = model.analyze(model.Request(ant="dipole", band="20m", h_ft=35, profile_text=text))
        p = res["provenance"]
        self.assertEqual(res["model_version"], model.MODEL_VERSION)
        self.assertEqual(p["terrain"]["source"], "Profile file")
        self.assertEqual(p["terrain"]["points"], 148)
        self.assertEqual(p["engine"]["sha256"], "d8273f231c1c3234c6219c38a021077c60870704ecc79e9373e9b68e6e6ffc84")
        self.assertEqual(p["engine"]["library"], engine.info()["library"])
        self.assertIn("34.5", p["continuation"])
        self.assertIn("points_out", p["profile_reduction"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
