"""Analyze an area: the parts that need no network. Run: python -m unittest test_area"""
import gzip
import json
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

import numpy as np

from terrain_lab import area, ground, land, parks, part, places, ready, sharpen, sota, update

ALL = list(area.aoa.REGION_NAMES)


def box(la, lo, d=.01):
    return [[la - d, lo - d], [la - d, lo + d], [la + d, lo + d], [la + d, lo - d]]


class Names(unittest.TestCase):
    def test_what_land_is_called(self):
        for address, name in (({"hamlet": "Salt Flat", "county": "Hudspeth County", "state": "Texas", "country": "United States", "country_code": "us"}, "Near Salt Flat, Texas"),
                              ({"county": "Hudspeth County", "state": "Texas", "country": "United States", "country_code": "us"}, "Hudspeth County, Texas"),
                              ({"village": "Zermatt", "state": "Valais", "country": "Switzerland", "country_code": "ch"}, "Near Zermatt, Switzerland"),
                              ({"state": "Nevada", "country": "United States", "country_code": "us"}, "Nevada"), ({}, "")):
            with mock.patch.object(places, "_json", side_effect=[{"address": address}, []]), mock.patch.object(places.time, "sleep"):
                self.assertEqual(places.near([-105, 31.8, -104.8, 32]), name)

    def test_without_a_town_the_best_known_peak_names_it(self):
        peaks = [{"name": n, "importance": i, "lat": str(la), "lon": "-104.9"} for n, i, la in (("Far Hill", .16, 31.99), ("El Capitan", .308, 31.81), ("Near Hill", .16, 31.9))]
        with mock.patch.object(places, "_json", side_effect=[{"address": {"county": "Culberson County", "state": "Texas", "country_code": "us"}}, peaks]), mock.patch.object(places.time, "sleep"):
            self.assertEqual(places.near([-105, 31.8, -104.8, 32]), "Near El Capitan, Texas")

    def test_places_are_filled_in_once_and_forgotten(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(area, "SAVED", ground.Path(d)), mock.patch.object(area.time, "sleep"), \
                mock.patch.object(places, "near", return_value="Near Salt Flat, Texas") as near:
            key = "20261228-070000-abcdef"
            (area.SAVED / f"{key}.json").write_text(json.dumps({"id": key, "name": "", "made": 1, "km2": 9, "band": "20m", "height_ft": 30, "bounds": [-105, 31.8, -104.8, 32]}))
            self.assertTrue(area.saved()[0]["naming"])
            area.find_places(area.saved())
            with area._placing:                            # let go of when the lookup is done
                pass
            self.assertEqual((area.saved()[0]["title"], area.saved()[0]["naming"]), ("Near Salt Flat, Texas", False))
            area.find_places(area.saved())
            self.assertEqual(near.call_count, 1)
            area.forget(key)
            self.assertEqual(area._names(), {})


class Coordinates(unittest.TestCase):
    def test_the_ways_other_programs_write_them(self):
        for q in ("38.51151, -112.17925", "38.51151 -112.17925", "(38.51151,-112.17925)", "38.51151\t\u2212112.17925", "38.51151° N, 112.17925° W", "N38.51151 W112.17925",
                  "38.51151N 112.17925W", "38°30'41.4\"N 112°10'45.3\"W", "38°30\u203241.4\u2033N, 112°10\u203245.3\u2033W", "38 30.6906 N 112 10.755 W", "N 38° 30.6906 W 112° 10.755",
                  "38 30 41.4, -112 10 45.3", "Lat: 38.51151, Lon: -112.17925", "geo:38.51151,-112.17925", "https://www.google.com/maps/@38.51151,-112.17925,14z",
                  "https://maps.google.com/?q=38.51151,-112.17925", "-112.17925, 38.51151", "112.17925 W, 38.51151 N"):
            at = places.coordinates(q)
            self.assertIsNotNone(at, q)
            self.assertAlmostEqual(at[0], 38.51151, 4, q)
            self.assertAlmostEqual(at[1], -112.17925, 4, q)
        self.assertEqual(places.coordinates("-33.9, 151.2"), (-33.9, 151.2))

    def test_other_places_are_not_coordinates(self):
        for q in ("DM38", "FN31pk", "84701", "84701 1234", "95, 200", "12 Main St", "350 S 200 E, Richfield, UT", "US-0004", "S5-0001", "W5T/GU-001", "38.5 N, 112.1", "38.5 N, 40 S", ""):
            self.assertIsNone(places.coordinates(q), q)


class Planning(unittest.TestCase):
    def test_points_fall_inside_and_respect_the_limit(self):
        for detail, most in area.DETAIL.items():
            p = area.check(box(40, -100, .04), "20m", 30, ALL, detail, 14.2)
            self.assertLessEqual(p["points"], most * 1.1)
            self.assertGreater(p["points"], most / 5)

    def test_triangle_is_half_a_box(self):
        ring = [[40, -100], [40, -99.9], [40.1, -99.9]]
        _, _, _, lat, lon = area.grid(ring, "normal")
        self.assertAlmostEqual(area.inside(ring, lat, lon).mean(), .5, delta=.03)

    def test_bad_areas_are_explained(self):
        for ring in (box(40, -100, 1), box(85, 0), box(40, 179.95, .1), box(40, -100, 1e-5), [[1, 1], [2, 2]]):
            with self.assertRaises(area.AreaError):
                area.check(ring, "20m", 30, ALL, "quick", 14.2)

    def test_home_region_is_left_out(self):
        self.assertIn("USA", area.check(box(40, -100), "20m", 30, ALL, "quick", 14.2)["missing"])

    def test_a_map_needs_no_places(self):
        p = area.check(box(40, -100), "20m", 30, [], "quick", 14.2, mode="map")
        self.assertEqual((p["mode"], p["targets"], p["points"]), ("map", [], 0))
        for bad in ({}, {"mode": "other"}):
            with self.assertRaises(area.AreaError):
                area.check(box(40, -100), "20m", 30, [], "quick", 14.2, **bad)

    def test_order_is_complete_and_coarse_first(self):
        o = area.order(20, 17)
        self.assertEqual(sorted(o), list(range(340)))
        self.assertTrue(all(i % 20 % 8 == 0 and i // 20 % 8 == 0 for i in o[:9]))

    def test_leaders_keep_apart(self):
        _, _, _, lat, lon = area.grid(box(40, -100), "quick")
        got = area.pick(np.arange(len(lat), dtype=float), lat, lon, 5, 300, 1)
        self.assertEqual(got[0], len(lat) - 1)
        for i in got:
            for j in got:
                if i != j:
                    self.assertGreaterEqual(np.hypot((lat[i] - lat[j]) * 111320, (lon[i] - lon[j]) * 85270), 299)

    def test_only_unmeasured_ground_has_an_error(self):
        self.assertIsNone(area.error_db("bare", 1, False))
        self.assertEqual(area.error_db("surface", 1.0, False), 1.9)
        self.assertLess(area.error_db("surface", 0, True), area.error_db("surface", 1, True))

    def test_saved_names_cannot_leave_the_folder(self):
        with self.assertRaises(area.AreaError):
            area.load("../speed")


class Sources(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        for name, v in (("CACHE", ground.Path(self.dir.name)),):
            p = mock.patch.object(ground, name, v)
            p.start()
            self.addCleanup(p.stop)

    def read(self, **sources):
        """A block from made-up sources: a number fills it, None is no coverage, an exception is a service that is down."""
        def one(v):
            def f(bx, by):
                if isinstance(v, Exception):
                    raise v
                return v if v is None else np.array(np.broadcast_to(v, (ground.BLOCK, ground.BLOCK)), np.float32)
            return f
        with mock.patch.object(ground, "READ", {k: one(sources.get(k)) for k in ground.ORDER}):
            return ground.block(5, 5)

    def test_copernicus_comes_last(self):
        z, src, _ = self.read(usgs=1, gedtm=2, cop30=3)
        self.assertEqual((z.max(), src.max()), (1, ground.ORDER.index("usgs")))
        self.assertGreater(ground.ORDER.index("cop30"), max(ground.ORDER.index(k) for k in ("usgs", "mrdem", "ign", "gedtm")))

    def test_gaps_are_filled_by_the_next_source(self):
        half = np.where(np.arange(ground.BLOCK) < 450, 7, np.nan)
        z, src, _ = self.read(ign=half, cop30=3)
        self.assertEqual((z[0, 0], z[0, -1]), (7, 3))
        self.assertEqual(ground.ORDER[src[0, -1]], "cop30")

    def test_sea_only_when_copernicus_answered(self):
        z, _, failed = self.read(cop30=RuntimeError("down"))        # nothing is known here, so it must not turn into sea
        self.assertTrue(np.isnan(z).all())
        self.assertIn("cop30", failed)
        _, src, _ = self.read()                                      # answered, with nothing there (a failure isn't remembered)
        self.assertEqual(src.min(), ground.SEA)

    @unittest.skipIf(area.available(), "needs rasterio")
    def test_canada_stops_at_the_border(self):
        at = lambda lo, la: ground.in_canada(int((lo + 180) * 4), int((90 - la) * 4)).mean()
        self.assertEqual(at(-110.1, 49.1), 1)
        self.assertLess(at(-110.1, 48.9), .1)


    def test_finer_map_is_used_only_where_the_coarse_one_was(self):
        """West half USGS at 5 m, east half Copernicus at 9 m. The finer USGS map says 7 m everywhere, with a hole."""
        n, west = ground.BLOCK, lambda bx: np.arange(ground.BLOCK) + bx * ground.BLOCK < 320 * n + 450
        z = lambda bx, by, order=None: (np.where(west(bx), 5, 9) * np.ones((n, n), np.float32),
                                        np.where(west(bx), ground.ORDER.index("usgs"), ground.ORDER.index("cop30")) * np.ones((n, n), np.uint8), {})
        finer = np.full((n, n), 7, np.float32)
        finer[:10] = np.nan
        lon, lat = (320 * n + 450) / 3600 - 180, 90 - (200 * n + 450) / 3600
        with mock.patch.object(ground, "block", z), mock.patch.object(ground, "cover", lambda bx, by: np.zeros((n, n), np.uint8)), \
                mock.patch.object(ground, "FINER", {"usgs": lambda bx, by: finer.copy()}):
            G = ground.Ground(lon - .1, lat - .1, lon + .1, lat + .1, pad=100, sharp=True)
            P = ground.Ground(lon - .1, lat - .1, lon + .1, lat + .1, pad=100)
        at = lambda a, b: float(G.at(np.array([lat + a]), np.array([lon + b]))[0])
        self.assertEqual((at(.02, -.05), at(.02, .05)), (7, 9))
        self.assertEqual(float(G.fine[~G.sharp].min()), 5)
        self.assertEqual(G.fine.shape, tuple(3 * k for k in P.z.shape))

    def test_finer_map_that_is_down_stops_the_run(self):
        n = ground.BLOCK
        def down(bx, by):
            raise OSError("down")
        with mock.patch.object(ground, "block", lambda bx, by, order=None: (np.zeros((n, n), np.float32), np.zeros((n, n), np.uint8) + ground.ORDER.index("usgs"), {})), \
                mock.patch.object(ground, "cover", lambda bx, by: np.zeros((n, n), np.uint8)), mock.patch.object(ground, "FINER", {"usgs": down}):
            with self.assertRaisesRegex(ground.NotReached, "pick Fine"):
                ground.Ground(-100.01, 40, -100, 40.01, pad=100, sharp=True)


class Patience(unittest.TestCase):
    """Downloads that are stopped, slow or far too many."""
    N = ground.BLOCK

    def test_stop_does_not_wait_for_the_downloads(self):
        gone, asked = threading.Event(), []

        def slow(bx, by, order=None):
            asked.append(bx)
            gone.wait(20)
            return np.zeros((self.N, self.N), np.float32), np.zeros((self.N, self.N), np.uint8), {}
        stop, t = threading.Event(), time.time()
        threading.Timer(.4, stop.set).start()
        try:
            with mock.patch.object(ground, "block", slow), self.assertRaises(ground.Stopped):
                ground.Ground(-101, 40, -100, 41, stop=stop.is_set)
            self.assertLess(time.time() - t, 3)
        finally:
            gone.set()
        time.sleep(.3)
        self.assertLessEqual(len(asked), 8)                 # the ones in line are never asked for

    def test_a_failed_download_is_tried_again(self):
        tries = []

        def shaky():
            tries.append(1)
            if len(tries) < 3:
                raise OSError("HTTPSConnectionPool: Read timed out")
            return 7
        with mock.patch.object(ground.time, "sleep", lambda s: None):
            self.assertEqual(ground._ask("test-shaky", shaky), 7)

    def test_a_huge_park_reads_only_the_ground_around_its_spots(self):
        lat, lon = np.array([70., 70.01, 72.]), np.array([-90., -90.01, -80.])
        boxes = []

        class Small:
            def __init__(self, w, s, e, n, stop=None):
                boxes.append((w, s, e, n))
        job = mock.Mock(stop=threading.Event())
        with mock.patch.object(ground, "Ground", Small):
            got = ready.Job._pieces(job, [0, 1, 2], lat, lon)
        self.assertEqual(sorted(sorted(some) for _, some in got), [[0, 1], [2]])
        self.assertLess(max(e - w for w, _, e, _ in boxes), .1)
        self.assertGreater(ground.blocks(-95, 70, -75, 75), ready.AT_ONCE)


class Land(unittest.TestCase):
    def test_who_owns_a_summit(self):
        self.assertEqual(land._say([]), {"access": "private", "name": ""})
        self.assertEqual(land._say([("Big Park", "OA")]), {"access": "public", "name": "Big Park"})
        self.assertEqual(land._say([("Big Park", "OA"), ("Bird Refuge", "XA")]), {"access": "limited", "name": "Bird Refuge"})

    def test_only_us_summits_are_asked_about_and_once(self):
        asked = []

        def query(at, kind):
            asked.append(at)
            return [("Big Park", "OA")]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(land, "_file", ground.Path(d) / "land.json"), mock.patch.object(land, "_have", None), mock.patch.object(land, "_query", query):
            some = {"W5T/GU-001": (31.9, -104.9), "G/LD-001": (54.4, -3.2), "KH6/OA-001": (21.3, -158)}
            for _ in range(2):
                self.assertEqual({k: v["access"] for k, v in land.look(some).items()}, {"W5T/GU-001": "public", "KH6/OA-001": "public"})
        self.assertEqual(len(asked), 2)


@unittest.skipIf(area.available(), "needs the area engine and rasterio")
class View3D(unittest.TestCase):
    def test_heights_cover_the_area_and_a_margin(self):
        """North rises 1 m each arc-second: the rows come from the north, evenly, and stay within the size limit."""
        class Slope:
            def __init__(self, w, s, e, n, pad, sharp=False, stop=None):
                self.x0, self.y0 = int((w + 180) * 3600) - 5, int((90 - n) * 3600) - 5
                ny, nx = int((n - s) * 3600) + 12, int((e - w) * 3600) + 12
                self.z = np.repeat(1000 - np.arange(ny, dtype=np.float32)[:, None], nx, 1)

            def at(self, lat, lon):
                return ground.heights(self.z, self.x0, self.y0, lat, lon)
        for half in (.0006, .01, .4):                                # about 3 acres to 1,900 square miles
            with mock.patch.object(ground, "Ground", Slope):
                (w, s, e, n), nx, ny, z = area.heights({"bounds": [-100 - half, 40 - half, -100 + half, 40 + half]})
            self.assertEqual((z.shape, z.dtype), ((ny, nx), np.dtype("<f4")))
            self.assertTrue(60 <= min(nx, ny) and max(nx, ny) <= 1001)
            self.assertAlmostEqual(n - 40, half * 1.16, places=9)
            self.assertAlmostEqual(float(z[0, 0] - z[-1, 0]), (n - s) * 3600, delta=.1)
        d = {"bounds": [-100.01, 39.99, -99.99, 40.01]}
        with mock.patch.object(ground, "Ground", Slope):
            self.assertEqual(area.heights(d, box=(-100.02, 39.98, -99.98, 40.02))[0], (-100.02, 39.98, -99.98, 40.02))
        for box in ((-99.9, 39.9, -99.8, 40.1), (-101, 39, -99, 41)):      # somewhere else, too big
            with self.assertRaises(area.AreaError):
                area.heights(d, box=box)


class Sota(unittest.TestCase):
    """SOTA mode on a made-up cone of a mountain at 40 N, 100 W, on flat land."""
    TOP, GROUND = (40.0, -100.0), ground.Ground

    def land(self, *at):
        G = self.GROUND.__new__(self.GROUND)
        w, s, e, n = at
        G.x0, G.y0 = int((w + 180 - .06) * ground.PX), int((90 - n - .06) * ground.PX)
        ny, nx = int((n - s + .12) * ground.PX), int((e - w + .12) * ground.PX)
        la, lo = 90 - (G.y0 + np.arange(ny) + .5) / ground.PX, (G.x0 + np.arange(nx) + .5) / ground.PX - 180
        far = np.hypot((la[:, None] - 40) * 111320, (lo[None] + 100) * 85270)
        G.z = np.maximum(300, 900 - .5 * far).astype(np.float32)
        G.src, G.cover, G.failed, G.cover_ok = np.zeros((ny, nx), np.uint8), np.zeros((ny, nx), np.uint8), {}, True
        return G

    def test_points_stay_in_the_zone_and_under_the_limit(self):
        ring = [parks.circle(*self.TOP, km=.2)]
        for detail, most in sota.DETAIL.items():
            use = sota.grid(ring, detail)[-1]
            self.assertGreater(use.sum(), 0)
            self.assertLessEqual(use.sum(), max(most, area.size_km2(ring) * 1e6 / sota.WIDE_M ** 2) * 1.15)      # never farther apart than WIDE_M on a small top

    def test_no_summits_is_explained(self):
        with self.assertRaisesRegex(area.AreaError, "no SOTA summits"):
            sota.check(box(40, -100), "20m", 30, ALL, "quick", 14.2, [], 0)

    def test_only_the_zones_are_scored(self):
        """One summit works and one doesn't: the run goes on, scores nothing outside the zone and says which one failed."""
        found = [{"id": k, "name": k, "where": "Test", "lat": 40, "lon": -100, "high_m": 900} for k in ("W0/AA-001", "W0/AA-002")]
        ring = [parks.circle(*self.TOP, km=.05)]

        def zone(key, stop=None):
            if key.endswith("2"):
                raise ground.NotReached("down")
            return {"rings": ring, "top": self.TOP, "bare": True}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(area, "SAVED", ground.Path(d)), mock.patch.object(parks, "_zone", zone), \
                mock.patch.object(ground, "Ground", lambda *a, sharp=False, stop=None: self.land(*a)):
            job = sota.Job(sota.check(sota.around(*self.TOP), "20m", 30, ["EU", "JA"], "quick", 14.2, found, 2), "cone").start()
            job.thread.join(100)
            s = area.load(job.id)
            self.assertGreater(area.saved()[0]["best"], 0)
        good, bad = s["zones"]
        self.assertEqual((s["status"], s["mode"], s["count"], s["done"]), ("done", "sota", 2, good["points"]))
        self.assertNotIn("cells", s)
        self.assertTrue(bad["failed"])
        self.assertEqual(len(good["cells"]), good["nx"] * good["ny"])
        self.assertEqual(sum(v is not None for v in good["cells"]), good["points"])
        self.assertEqual(set(good["each"]), {"EU", "JA"})
        self.assertTrue(all(area.inside(ring, [g["lat"]], [g["lon"]])[0] for g in good["got"]))
        self.assertEqual(good["got"][0]["db"], max(g["db"] for g in good["got"]))


class OneSpot(unittest.TestCase):
    def area(self):
        T, _ = area.targets(40, -100, "20m", ["EU", "JA"])
        return {"bounds": [-100.05, 39.95, -99.95, 40.05], "targets": T, "band": "20m", "height_ft": 30, "mhz": 14.2}

    def test_flat_ground_is_zero_in_every_direction(self):
        flat = np.full((ground.BLOCK, ground.BLOCK), 300, np.float32)
        with mock.patch.object(ground, "block", lambda bx, by, order=None: (flat, np.full(flat.shape, ground.ORDER.index("usgs"), np.uint8), {})), \
                mock.patch.object(ground, "cover", lambda bx, by: np.zeros(flat.shape, np.uint8)):
            s = area.spot(self.area(), 40.01, -100.01)
            d = self.area()
            d["targets"], _ = area.targets(40, -100, "20m", ["EU", "POP"])
            quick = area.spots(d, [(40.01, -100.01), (39.99, -100)])
        self.assertEqual((s["db"], s["each"], s["ground_ft"], s["off_db"]), (0, {"EU": 0, "JA": 0}, 984, None))
        self.assertEqual([q["each"] for q in quick], [{"EU": 0, "POP": 0}] * 2)

    def test_a_map_without_scores(self):
        """No engine, no scores: only where the elevation came from. If the finer map is down it uses the other one."""
        flat, tried = np.full((ground.BLOCK, ground.BLOCK), 300, np.float32), []

        def down(bx, by):
            tried.append(1)
            raise OSError("down")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(area, "SAVED", ground.Path(d)), mock.patch.object(ground, "sharp_here", lambda *a: True), \
                mock.patch.object(ground, "FINER", {"usgs": down}), mock.patch.object(area, "library", lambda: 1 / 0), \
                mock.patch.object(ground, "block", lambda bx, by, order=None: (flat, np.full(flat.shape, ground.ORDER.index("usgs"), np.uint8), {})), \
                mock.patch.object(ground, "cover", lambda bx, by: np.zeros(flat.shape, np.uint8)):
            job = area.Job(area.check(box(40, -100), "20m", 30, [], "quick", 14.2, mode="map"), "flat").start()
            job.thread.join(60)
            s = area.load(job.id)
            self.assertEqual(area.saved()[0]["mode"], "map")
            self.assertIsNone(area.saved()[0]["best"])
            self.assertTrue((area.heights(s)[3] == 300).all())
            with self.assertRaisesRegex(area.AreaError, "without scores"):
                area.spot(s, 40, -100)
        self.assertTrue(tried)
        self.assertEqual((s["status"], s["targets"], s["ground_ft"], s["sources"][0]["id"]), ("done", [], {"low": 984, "high": 984}, "usgs"))
        self.assertFalse({"cells", "best", "worst", "spread", "sharp"} & set(s))

    def test_water_and_places_outside_are_explained(self):
        sea = np.zeros((ground.BLOCK, ground.BLOCK), np.float32)
        with mock.patch.object(ground, "block", lambda bx, by, order=None: (sea, np.full(sea.shape, ground.SEA, np.uint8), {})), \
                mock.patch.object(ground, "cover", lambda bx, by: np.zeros(sea.shape, np.uint8)):
            with self.assertRaisesRegex(area.AreaError, "water"):
                area.spot(self.area(), 40, -100)
        with self.assertRaisesRegex(area.AreaError, "outside"):
            area.spot(self.area(), 41, -100)


class SaltWater(unittest.TestCase):
    """The estimate for a vertical near salt water (terrain_lab/salt.py), without the network."""
    def near(self, m, high=5, band="20m"):
        T, _ = area.targets(28, -97, "20m", ["EU", "AF"])
        with mock.patch.object(area.salt, "salt_map", lambda lat, lon, half: m(round(half / 10))):
            return area.salt.near(28, -97, high, band, 14.2, T, np.zeros(34))

    @staticmethod
    def shore(cells):
        """Salt water everywhere from this many 10 m cells to the east on."""
        def make(n):
            m = np.zeros((2 * n + 1, 2 * n + 1), bool)
            m[:, n + cells:] = True
            return m
        return make

    def test_all_salt_water_matches_the_reflection_formula(self):
        """Over one kind of ground the step-by-step sum has a known answer: 1 + the reflection coefficient."""
        g, lam = area.salt.gain(np.ones((1, area.salt.N)), 299.792458 / 14.2)[0], 299.792458 / 14.2
        th = np.radians(area.salt.ELEV)
        field = lambda soil: abs(2 * np.sin(th) / (np.sin(th) + area.salt._impedance(area.engine.SOIL_TYPES[soil], lam, th)))
        self.assertLess(abs(g - 20 * np.log10(field("Salt water") / field("Average")))[:9].max(), .3)
        self.assertLess(abs(area.salt.gain(np.zeros((1, area.salt.N)), lam)).max(), .01)

    def test_only_toward_the_water_and_less_farther_back(self):
        close, back = self.near(self.shore(1)), self.near(self.shore(10))
        self.assertEqual((close["ft"], back["ft"]), (30, 330))
        self.assertGreater(close["gain"][9], back["gain"][9] + 3)
        self.assertAlmostEqual(close["gain"][27], 0, places=1)
        self.assertGreater(close["each"]["AF"][0], 3)

    def test_best_places_are_dry_and_face_the_target(self):
        """An island 600 m across: toward the east its east shore comes first, toward the west its west shore, and never a place in the water."""
        lat0, lon0, kx = 28.0, -97.0, 111320 * np.cos(np.radians(28))
        def sea(lat, lon, half, cell):
            n = round(half / cell)
            y = (np.arange(n, -n - 1, -1) * cell + (lat - lat0) * 111320)[:, None]
            x = np.arange(-n, n + 1) * cell + (lon - lon0) * kx
            return (abs(x) > 300) | (abs(y) > 300), lat0 + y[:, 0] / 111320, lon0 + x / kx
        x, y = (v.ravel() for v in np.meshgrid(np.arange(-500, 501, 40), np.arange(-200, 201, 40)))
        with mock.patch.object(area.salt, "_joined", lambda a, o: sea(a / 9, o / 9, 25000, 30.0)), \
                mock.patch.object(area.salt, "salt_map", lambda lat, lon, half: sea(lat, lon, half, 10.0)[0]):
            got = {deg: area.salt.shore((lat0 + y / 111320, lon0 + x / kx), [deg], 14.2) for deg in (90, 270)}
        self.assertTrue(all(abs(x[i]) <= 300 for v in got.values() for i in v))
        self.assertGreater(x[got[90][0]], 240)
        self.assertLess(x[got[270][0]], -240)

    def test_says_nothing_or_too_high(self):
        self.assertIsNone(self.near(lambda n: None))
        self.assertIsNone(self.near(self.shore(60)))
        self.assertIsNone(self.near(self.shore(1), band="80m"))
        self.assertEqual(self.near(self.shore(1), high=100), {"high": True})


class Ridge(ground.Ground):
    def __init__(self, w, s, e, n, pad=0, progress=None, sharp=False, stop=None):
        self.x0, self.y0 = int((w + 180 - .07) * 3600), int((90 - n - .06) * 3600)
        ny, nx = int((n - s + .12) * 3600), int((e - w + .14) * 3600)
        x = ((self.x0 + np.arange(nx)) / 3600 - 80)[None] / .08       # a ridge at 100 west, whichever part of it is asked for
        self.z = np.array(np.broadcast_to(300 * np.exp(-(x / .1) ** 2), (ny, nx)), np.float32)
        self.src = np.full((ny, nx), ground.ORDER.index("cop30"), np.uint8)
        self.cover, self.cover_ok, self.failed = np.full((ny, nx), 10, np.uint8), True, {}


class WholeRun(unittest.TestCase):
    def test_a_ridge_beats_the_valley(self):
        ring = box(40, -100, .008)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ground, "Ground", Ridge), \
                mock.patch.object(area, "SAVED", ground.Path(d) / "new"), mock.patch.object(area, "_learn"), \
                mock.patch.dict(os.environ, HFTA_AREA_CORES="2"):      # "new": a first run, nothing saved yet
            job = area.Job(area.check(ring, "20m", 30, ["EU", "JA"], "quick", 14.2), "ridge").start()
            t = time.time()
            job.thread.join(120)
            s = job.state()
            self.assertEqual((s["status"], s["error"]), ("done", None), f"after {time.time() - t:.0f} s")
            self.assertGreater(s["best"][0]["db"], s["worst"][0]["db"] + 1)
            self.assertEqual(s["warning"]["off_db"], 3.2)
            self.assertEqual(area.load(s["id"])["best"], s["best"])
            self.assertEqual(area.saved()[0]["name"], "ridge")
            area.rename(s["id"], "  My   ridge ")
            self.assertEqual(area.saved()[0]["title"], "My ridge")
            area.rename(s["id"], "")
            self.assertEqual(area.saved()[0]["title"], "ridge")
            raw = np.frombuffer(area.toward(s["id"]), np.int8).reshape(2, -1)       # each target's own map averages to the shown one
            cells = np.array([np.nan if c is None else c for c in s["cells"]])
            self.assertTrue(((raw[0] == area.NONE) == np.isnan(cells)).all())
            self.assertLess(np.nanmax(np.abs(np.where(np.abs(raw).max(0) < 127, raw.mean(0) - cells, 0))), 1.6)
            for k in ("EU", "JA"):
                top = [x["each"][k] for x in s["by"][k]["best"]]
                self.assertEqual(top, sorted(top, reverse=True))
                self.assertGreater(top[0], s["by"][k]["worst"][0]["each"][k])
            paths = s["points"] * len(s["targets"])
            self.assertEqual(s["work"], {"paths": paths, "heights": paths * 148, "strengths": paths * 140})
            self.assertGreater(s["ground"]["points"], 0)
            self.sharpened(s, cells)
            old = {k: v for k, v in s.items() if k != "work"}          # saved by an earlier version
            area.save(old)
            self.assertEqual(area.load(s["id"])["work"], s["work"])

    def test_parts_of_a_plain_map(self):
        def run(d, lat, lon, **set):
            plans = part.check(d, lat, lon, set.get("band", "20m"), set.get("height", 30), ["EU", "JA"], 14.2)
            job = part.Job(plans[.5], d).start()
            job.thread.join(120)
            self.assertEqual((job.status, job.error), ("done", None))
            return plans[.5], area.load(d["id"])
        ring = box(40, -100, .04)
        with tempfile.TemporaryDirectory() as t, mock.patch.object(ground, "Ground", Ridge), mock.patch.object(ground, "sharp_here", lambda *a: False), \
                mock.patch.object(area, "SAVED", ground.Path(t)), mock.patch.object(area, "_learn"), mock.patch.dict(os.environ, HFTA_AREA_CORES="2"):
            job = area.Job(area.check(ring, "20m", 30, [], "quick", 14.2, mode="map"), "plain").start()
            job.thread.join(60)
            plain = area.load(job.id)
            p, one = run(plain, 40, -100)
            scored = lambda d: np.array([c is not None for c in d["cells"]])
            self.assertEqual((one["id"], one["mode"], one["name"], one["made"], one["parts"]), (plain["id"], "full", "plain", plain["made"], [p["part"]]))
            self.assertEqual((scored(one) == p["use"]).all() and one["points"], p["use"].sum())
            sharpen._keep(one["id"], 2, (0, 0), b"x")
            q, two = run(one, 40.01, -100.01, band="10m", height=60)          # it overlaps the first, and keeps that one's antenna
            self.assertEqual((two["band"], two["height_ft"], len(two["parts"])), ("20m", 30, 2))
            self.assertEqual((scored(two) == (p["use"] | q["use"])).all() and two["points"], p["points"] + q["points"])
            self.assertFalse((p["use"] & q["use"]).any())
            self.assertEqual([c for c, u in zip(two["cells"], p["use"]) if u], [c for c in one["cells"] if c is not None])
            self.assertEqual(sharpen._kept(one["id"], 2, [(0, 0)]), {})       # that said "no score" where there is one now
            top = [x["db"] for x in two["best"]]
            self.assertEqual(top, sorted(top, reverse=True))
            self.assertGreaterEqual(top[0], one["best"][0]["db"])
            self.assertEqual(part.check(two, 40, -100, "20m", 30, [], 14.2)[.5]["points"], 0)
            for why, d, at in (("scores already", {**plain, "mode": "full"}, 40), ("outside", plain, 41)):
                with self.assertRaisesRegex(area.AreaError, why):
                    part.check(d, at, -100, "20m", 30, ["EU"], 14.2)
            zone = [-99.985, 39.975, -99.98, 39.98]                           # a summit's small zone: all of it is scored, with a little around it
            z = part.check(two, 39.977, -99.982, "20m", 30, [], 14.2, zone)["zone"]
            la, lo = area.places_on(two["bounds"], two["nx"], two["ny"])
            self.assertGreaterEqual(z["points"], 4)
            self.assertTrue(z["use"][part._in(zone, la, lo)].all())
            self.assertNotIn("zone", part.check(two, 39.977, -99.982, "20m", 30, [], 14.2))
            before = area.load(one["id"])                                     # one that's stopped leaves the map as it was
            job = part.Job(part.check(before, 40.03, -99.97, "20m", 30, [], 14.2)[2], before)
            job.stop.set()
            job.start().thread.join(60)
            self.assertEqual((job.status, area.load(one["id"])), ("stopped", before))

    def test_done_means_saved(self):
        """The page asks for the saved map the moment it hears "done", so the slowest disk must not be able to lose that race."""
        write = area.save
        with tempfile.TemporaryDirectory() as d, mock.patch.object(area, "SAVED", ground.Path(d) / "new"), \
                mock.patch.object(area.Job, "_map"), mock.patch.object(area, "save", lambda s: (time.sleep(.3), write(s))):
            job = area.Job(area.check(box(40, -100, .008), "20m", 30, [], "quick", 14.2, mode="map")).start()
            while job.state()["status"] == "running":
                time.sleep(.01)
            self.assertEqual(area.load(job.id)["status"], "done")
            job.thread.join(10)

    def sharpened(self, s, cells):
        d, tiles, t = area.load(s["id"]), [(0, 0), (1, 0), (0, 1), (1, 1), (900, 0)], time.time()
        self.assertEqual(sharpen.look(d, 2, [], soon=True), ({}, 0))    # gets ready, without anything to do yet
        crew = sharpen._crew
        ready, left = sharpen.look(d, 2, tiles)
        self.assertIs(sharpen._crew, crew)
        self.assertEqual((ready, left), ({}, 4))           # it answers at once, and leaves out what isn't in the area
        for ask in ([], tiles[:1], tiles):                 # the view moves on and comes back
            left = sharpen.look(d, 2, ask)[1]
        while left and time.time() - t < 60:
            time.sleep(.3)
            ready, left = sharpen.look(d, 2, tiles)
        self.assertEqual(len(ready), 4)
        n = sharpen.SIDE
        fine = np.zeros((2, 2 * n, 2 * n))
        for (i, j), raw in ready.items():
            fine[:, j * n:j * n + n, i * n:i * n + n] = np.frombuffer(raw, np.int8).reshape(2, n, n)
        self.assertGreater((fine != area.NONE).mean(), .9)
        four = fine.mean(0).reshape(n, 2, n, 2).mean((1, 3))            # the four small squares of each of the area's own
        self.assertLess(np.nanmedian(np.abs(four - cells.reshape(d["ny"], d["nx"])[:n, :n])), 5)
        sharpen.stop()
        with mock.patch.object(sharpen, "Crew", side_effect=AssertionError("these are kept")):
            self.assertEqual(sharpen.look(d, 2, tiles)[0], ready)
        with self.assertRaises(area.AreaError):
            sharpen.look(d, 4, tiles)                      # closer together than the elevation's own points
        area.save({**d, "id": "20260101-000000-abcdef"})
        sharpen._keep("20260101-000000-abcdef", 2, (0, 0), b"x")
        area.forget("20260101-000000-abcdef")
        self.assertEqual(list(area.SAVED.glob("20260101*")), [])


class Parks(unittest.TestCase):
    """Park files, outlines in several pieces and the US population target, without the network."""
    HOLED = [box(40, -100, .1), box(40, -100, .05), box(40, -99.7, .05)]      # a square with a hole, and an island

    @staticmethod
    def file(bb, lines):
        """A park file as pota-terrain writes it: lines are (kind, [(x, y), ...]) on its grid."""
        out = bytearray()
        for kind, pts in lines:
            v, x, y = [4 * len(pts) + kind], 0, 0
            for a, b in pts:
                v += [2 * (a - x) if a >= x else -2 * (a - x) - 1, 2 * (b - y) if b >= y else -2 * (b - y) - 1]
                x, y = a, b
            for n in v:
                while n > 127:
                    out.append(n & 127 | 128)
                    n >>= 7
                out.append(n)
        head = json.dumps({"bb": bb, "n": len(lines)}).encode()
        return len(head).to_bytes(2, "little") + head + bytes(out)

    def test_reads_the_widest_view(self):
        near = self.file([-100, 40, -99, 41], [(0, [(0, 0), (9, 0), (9, 9), (0, 0)])])
        wide = self.file([-102, 40, -100, 41], [(0, [(0, 0), (2880, 0), (2880, 1840), (0, 1840), (0, 0)]), (1, [(1440, 920), (0, 0)]), (2, [(5, 5), (300, 5)])])
        rings, lines = parks.read(gzip.compress(near + wide))
        self.assertEqual(rings, [[[41, -102], [41, -100], [40, -100], [40, -102]]])
        self.assertEqual([q["road"] for q in lines], [True, False])
        self.assertEqual(lines[0]["line"], [[40.5, -101], [41, -102]])

    def test_ready_made_map(self):
        """A park POTA Terrain has scored opens as a saved area, with its lists scored again, and is used again the next time."""
        nx, ny, bb = 24, 16, [-100.02, 39.99, -99.98, 40.01]
        head = json.dumps({"bb": bb}).encode()
        g = np.full((2, ny, nx), area.NONE, np.int8)
        g[:, 2:14, 3:21] = np.arange(18) * 4 - 30                            # better toward the east
        q = np.where(np.repeat(g[:1], 6, 0) == area.NONE, area.NONE, np.repeat(g[:1], 6, 0) // 5).astype(np.int8)
        files = {f"{k}/ks-US-0001.gz": gzip.compress(np.array([nx, ny, len(head)], "<u2").tobytes() + head + v.tobytes()) for k, v in (("g", g), ("q", q))}
        files["places.json"] = b'[["US-0001",40,-100,"ks"]]'

        class Flat(ground.Ground):
            def __init__(self, w, s, e, n, pad=4600, progress=None, sharp=False, stop=None):
                self.x0, self.y0 = int((w + 180 - .06) * 3600), int((90 - n - .05) * 3600)
                size = int((n - s + .1) * 3600), int((e - w + .12) * 3600)
                self.z, self.src = np.full(size, 300, np.float32), np.zeros(size, np.uint8)
                self.cover, self.cover_ok, self.failed = np.full(size, 10, np.uint8), True, {}
        park = {"id": "US-0001", "name": "Test Park", "shape": "outline", "rings": [box(40, -100, .009)]}
        ready._places.cache_clear()
        self.addCleanup(ready._places.cache_clear)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ground, "Ground", Flat), mock.patch.object(area, "SAVED", ground.Path(d) / "new"), \
                mock.patch.object(parks, "_fetch", lambda path, keep=None: files.get(path)), mock.patch.object(parks, "park", lambda key: park):
            self.assertIsNone(ready.kept("US-0001"))
            job = ready.Job(p := ready.plan("k-0001", 14.2), p["name"]).start()
            job.thread.join(60)
            s = area.load(job.id)
            self.assertEqual((s["status"], s["error"], s["ready"], s["park"]), ("done", None, True, "US-0001"))
            self.assertEqual((s["points"], s["bounds"], len(s["targets"])), (12 * 18, bb, 7))
            self.assertEqual(s["cells"][2 * nx + 3], round(np.mean([-30] + [-30] * 6)))
            self.assertIsNone(s["cells"][0])
            self.assertLess(abs(s["best"][0]["db"]), .3)                    # flat land, whatever the grid says
            self.assertEqual(len(area.toward(job.id)), 7 * nx * ny)
            self.assertEqual(ready.kept("US-0001"), job.id)
            self.assertEqual((ready.here(40.005, -100.005), ready.here(40.3, -100)), ("US-0001", None))      # a click inside the park, and one beside it
            small = ready.preview("US-0001", 14.2)                          # the same colors, for the map in its popup
            self.assertEqual((small["bounds"], small["nx"], small["ny"]), (bb, nx, ny))
            self.assertEqual((small["cells"][0], small["cells"][2 * nx + 3]), (None, s["cells"][2 * nx + 3]))
            with self.assertRaises(parks.NoPark):
                ready.plan("US-0002", 14.2)

    def test_ready_made_map_across_a_state_line(self):
        """The parts of a park in two states become one map: each part's scores stay where they were, and none is lost."""
        west, east = np.full(24 * 16, np.nan), np.full(12 * 16, np.nan)
        west[5 * 24 + 20], east[9 * 12 + 1], east[0] = 3., -4., 1.
        whole = ready.together([([-101., 40., -100., 41.], 24, 16, {"EU": west}), ([-100., 39.5, -99., 40.5], 12, 16, {"EU": east})])
        (w, s, e, n), nx, ny, v = whole
        self.assertEqual((w, s, e, n, nx, ny), (-101., 39.5, -99., 41., 48, 24))
        v = v["EU"].reshape(ny, nx)
        at = lambda lat, lon: v[int((n - lat) / (n - s) * ny), int((lon - w) / (e - w) * nx)]
        self.assertEqual([at(41 - 5.5 / 16, -101 + 20.5 / 24), at(40.5 - 9.5 / 16, -100 + 1.4 / 12), at(40.5 - .5 / 16, -100 + .4 / 12)], [3., -4., 1.])
        self.assertEqual(set(v[~np.isnan(v)]), {3., -4., 1.})
        part = (whole[0], nx, ny, {"EU": v})
        self.assertIs(ready.together([part]), part)

    def test_outline_across_a_state_line(self):
        """A park in two states gets both parts of its outline."""
        files = {"parks.json": b'[["US-0034","Smokies","tn nc"],["US-0001","One","ks"]]', "l/tn-US-0034.gz": b"a", "l/nc-US-0034.gz": b"b", "l/ks-US-0001.gz": b"c"}
        entry = lambda p: {"id": p[0], "name": p[0], "where": "TN" if p[0] == "US-0034" else "KS", "outline": True}
        for q in (parks._areas, parks.park):
            q.cache_clear()
            self.addCleanup(q.cache_clear)
        with mock.patch.object(parks, "_fetch", lambda path, keep=None: files.get(path)), mock.patch.object(parks, "_all", lambda: [["US-0034"], ["US-0001"]]), \
                mock.patch.object(parks, "_entry", entry), mock.patch.object(parks, "read", lambda raw: ([raw], [raw])):
            self.assertEqual(parks.park("US-0034")["rings"], [b"a", b"b"])
            self.assertEqual(parks.park("US-0001")["rings"], [b"c"])

    def test_numbers_and_names(self):
        self.assertEqual([parks.number(q) for q in ("us-0035", "K-0035", "US 0035", "ve 1234", "Austin")], ["US-0035", "US-0035", "US-0035", "CA-1234", None])
        P = [["FR-0001", "Big Forest", "FR-NOR"], ["US-0006", "Big Bend National Park", "US-TX"], ["US-0002", "Little Big Bend", "US-TX"]]
        with mock.patch.object(parks, "_all", lambda: P), mock.patch.object(parks, "_others", side_effect=parks.NoPark("offline")):
            self.assertEqual([p["id"] for p in parks.find("big")], ["US-0006", "US-0002", "FR-0001"])
            self.assertEqual([p["id"] for p in parks.find("K-0006")], ["US-0006"])
            self.assertEqual(parks.find("no such"), [])

    def test_sota_and_wwff_lists(self):
        sota = parks.read_sota(b"""SOTA Summits List (Date=27/12/2026)
SummitCode,AssociationName,RegionName,SummitName,AltM,AltFt,GridRef1,GridRef2,Longitude,Latitude,Points,BonusPoints,ValidFrom,ValidTo,ActivationCount,ActivationDate,ActivationCall
W0/AA-001,USA - Test,Test,"Tall, Peak",2000,6562,-105,40,-105,40,10,3,01/01/2020,31/12/2099,33,14/12/2026,K5OHY
W0/AA-003,USA - Test,Test,New,2000,6562,-105,40,-105,40,8,0,01/01/2020,31/12/2099,0,,
W0/AA-002,USA - Test,Test,Gone,2000,6562,-105,40,-105,40,10,0,01/01/2010,31/12/2015,0,,
""")
        self.assertEqual(sota, {"W0/AA-001": ("Tall, Peak", "USA - Test", 40, -105, 2000, {"points": 10, "bonus": 3, "count": 33, "last": "2026-12-14", "by": "K5OHY"}),
                                "W0/AA-003": ("New", "USA - Test", 40, -105, 2000, {"points": 8, "bonus": 0, "count": 0, "last": None, "by": ""})})
        wwff = parks.read_wwff(b"reference,status,name,program,latitude,longitude\nDLFF-0001,active,Forest,DLFF,48.9,13.4\nDLFF-0002,deleted,Old,DLFF,48,13\nDLFF-0003,active,Nowhere,DLFF,-,-\n")
        self.assertEqual(wwff, {"DLFF-0001": ("Forest", "DLFF", 48.9, 13.4, None)})
        self.assertEqual([parks.number(q) for q in ("w0/aa-001", "dlff-0001")], ["W0/AA-001", "DLFF-0001"])
        with mock.patch.object(parks, "_all", lambda: []), mock.patch.object(parks, "_others", lambda k: sota if k == "SOTA" else wwff):
            self.assertEqual([p["id"] for p in parks.find("tall peak")], ["W0/AA-001"])
            p = parks.park.__wrapped__("dlff-0001")
        self.assertEqual((p["shape"], p["lines"]), ("rough", None))
        self.assertAlmostEqual(area.size_km2(p["rings"]), np.pi * parks.ROUGH_KM ** 2, delta=.1)

    def test_summits_in_an_area(self):
        L = {"W0/AA-001": ("In", "Test", 40.08, -100, 900), "W0/AA-002": ("In the hole", "Test", 40, -100, 3000), "W0/AA-003": ("Higher", "Test", 40, -99.7, 2000), "W0/AA-004": ("Out", "Test", 41, -100, 2500)}
        with mock.patch.object(parks, "_others", lambda k: L):
            self.assertEqual([p["id"] for p in parks.summits(self.HOLED)[0]], ["W0/AA-003", "W0/AA-001"])
            found, count = parks.summits(self.HOLED, 1)
            self.assertEqual(([p["name"] for p in found], count), (["Higher"], 2))
            self.assertEqual(parks.summits(box(10, 10, .1)), ([], 0))

    def test_summits_for_the_map(self):
        import server
        L = {f"W0/AA-{k:03}": (f"No {k}", "Test", 40, -100 + k / 1000, 100 + k) for k in range(1, 400)}
        with mock.patch.object(parks, "_others", lambda k: L), mock.patch.object(area, "available", lambda: None):
            r = server.summits_in_view(-100.5, 39.5, -99, 40.5)
            self.assertEqual((len(r["summits"]), r["count"], r["summits"][0]["name"]), (300, 399, "No 399"))
            self.assertEqual(server.summits_in_view(10, 10, 11, 11), {"summits": [], "count": 0})

    def test_activation_zone_of_a_cone(self):
        """A cone that falls 1 m every 4 m, with a second top beyond a dip: the zone is a circle of 100 m around the first."""
        class Cones(ground.Ground):
            def __init__(self, w, s, e, n, pad=0, order=None, progress=None, sharp=False, stop=None):
                self.src = np.full((1, 1), ground.ORDER.index("usgs"), np.uint8)

            def index(self, lat, lon):
                return np.zeros(len(lat), int), np.zeros(len(lat), int)

            def at(self, lat, lon):
                x, y = (lon + 105) * 111320 * np.cos(np.radians(40)), (lat - 40) * 111320
                return 1000 - np.minimum(np.hypot(x, y), np.hypot(x - 400, y)) / 4

        with mock.patch.object(ground, "Ground", Cones):
            rings, top, bare = parks.zone(40.0003, -105, 1000)      # listed 33 m off
            sharp = parks.zone(40, -105, 1010)[0]                   # the map is 10 m short of the real top
        w, s, e, n = area.bounds(rings)
        self.assertEqual((len(rings), bare), (1, True))
        self.assertAlmostEqual(area.size_km2(rings), np.pi * .1 ** 2, delta=.0015)
        self.assertAlmostEqual((n - s) * 111320, 200, delta=12)
        self.assertAlmostEqual(area.size_km2(sharp), np.pi * .06 ** 2, delta=.0015)
        self.assertLess(abs(top[0] - 40) + abs(top[1] + 105), 1e-4)

    def test_whole_zone_of_a_wide_flat_top(self):
        """A mesa 20 km long, its summit near one end: the outline goes all the way around, not to the edge of the first look."""
        class Mesa(ground.Ground):
            def __init__(self, w, s, e, n, pad=0, order=None, progress=None, sharp=False, stop=None):
                self.src = np.full((1, 1), ground.ORDER.index("usgs"), np.uint8)

            def index(self, lat, lon):
                return np.zeros(len(lat), int), np.zeros(len(lat), int)

            def at(self, lat, lon):
                x, y = (lon + 105) * 111320 * np.cos(np.radians(40)), (lat - 40) * 111320
                return np.where((x > -2000) & (x < 18000) & (abs(y) < 1500), 1000 - np.hypot(x, y) / 2000, 800)
        with mock.patch.object(ground, "Ground", Mesa):
            rings = parks.zone(40, -105, 1000)[0]
        self.assertAlmostEqual(area.size_km2(rings), 60, delta=1.5)

    def test_holes_and_islands(self):
        at = np.array([40.08, 40, 40, 40]), np.array([-100, -100, -99.7, -99.8])
        self.assertEqual(area.inside(self.HOLED, *at).tolist(), [True, False, True, False])
        one = area.size_km2(box(40, -100, .05))
        self.assertAlmostEqual(area.size_km2(self.HOLED) / one, 4, delta=.02)      # 4 squares less the hole, and the island
        w, s, e, n = area.bounds(self.HOLED)
        self.assertEqual([round(v, 6) for v in (w, s, e, n)], [-100.1, 39.9, -99.65, 40.1])

    def test_one_line_is_the_same_as_before(self):
        rng, ring = np.random.default_rng(3), [[40 + .1 * np.sin(a) * (1 + .5 * np.cos(5 * a)), -100 + .1 * np.cos(a)] for a in np.linspace(0, 6.2, 60)]
        lat, lon = 40 + rng.uniform(-.2, .2, 3000), -100 + rng.uniform(-.2, .2, 3000)
        slow = [sum((a > y) != (c > y) and x < (d - b) * (y - a) / (c - a) + b for (a, b), (c, d) in zip(ring, ring[1:] + ring[:1])) % 2 == 1 for y, x in zip(lat, lon)]
        self.assertEqual(area.inside(ring, lat, lon).tolist(), slow)

    def test_pieces_too_far_apart(self):
        with self.assertRaisesRegex(area.AreaError, "too far apart"):
            area.check([box(40, -100, .01), box(41, -98, .01)], "20m", 30, ["EU"], "quick", 14.2, "US-0001")
        with self.assertRaisesRegex(area.AreaError, "part of it"):
            area.check([box(40, -100, .3)], "20m", 30, ["EU"], "quick", 14.2, "US-0001")

    def test_us_population(self):
        T, missing = area.targets(31.9, -104.9, "20m", ["EU", "POP"])
        self.assertEqual(([t["id"] for t in T], missing), (["EU", "POP"], []))
        us = T[1]
        self.assertAlmostEqual(sum(w["share"] for w in us["ways"]), 1, places=9)
        self.assertEqual(us["deg"], 60)                    # the cities of the East
        self.assertTrue(all(w["deg"] % 10 == 0 for w in us["ways"]))
        self.assertEqual(area.directions(T), 1 + len({w["deg"] for w in us["ways"]}))
        self.assertAlmostEqual(sum(w["share"] for w in area._shown(us)["ways"]), 1, delta=.01)
        for lat, lon, band in ((31.9, -104.9, "40m"), (50, 10, "20m"), (-30, -60, "20m")):
            self.assertEqual(area.targets(lat, lon, band, ["POP"]), ([], ["US population"]))


class Update(unittest.TestCase):
    def ask(self, have, tag="v0.9.10", kind="Linux", body="", files=("HF-Terrain-Lab-Linux.tar.gz", "HF-Terrain-Lab-Mac.tar.gz", "HF-Terrain-Lab-Windows.zip"), **get):
        got = mock.Mock(json=lambda: {"tag_name": tag, "body": body, "assets": [{"name": f} for f in files]})
        with mock.patch.dict(os.environ, HFTA_VERSION=have), mock.patch.dict(update._last, clear=True), \
             mock.patch.object(update, "system", return_value=kind), mock.patch.object(update.requests, "get", **(get or {"return_value": got})) as g:
            r = update.check()
            self.assertEqual(update.check(), r)
            self.assertLessEqual(g.call_count, 1)          # the answer is kept for a while, also when there is none
            return r, g.call_count

    def test_newer(self):
        r, _ = self.ask("v0.9.9")                          # 10 comes after 9
        self.assertEqual((r["have"], r["new"]), ("0.9.9", "0.9.10"))
        self.assertIn("HF-Terrain-Lab-Linux.tar.gz", r["command"])
        self.assertTrue(self.ask("0.9.9", kind="Windows")[0]["download"].endswith("HF-Terrain-Lab-Windows.zip"))

    def test_quiet(self):
        self.assertIsNone(self.ask("0.9.10")[0])
        self.assertIsNone(self.ask("0.10.0")[0])
        self.assertEqual(self.ask(""), (None, 0))          # the website and copies made with git don't even ask
        self.assertIsNone(self.ask("0.9.9", side_effect=update.requests.ConnectionError)[0])
        self.assertIsNone(self.ask("0.9.9", files=())[0])

    def test_mac_waits_for_its_own_copy(self):
        flow = (area.Path(update.__file__).parents[1] / ".github" / "workflows" / "desktop.yml").read_text(encoding="utf-8")
        self.assertIn(update.OLD_MAC, flow)
        self.assertIsNone(self.ask("0.9.9", kind="Mac", body=flow)[0])
        self.assertIsNotNone(self.ask("0.9.9", kind="Mac")[0])
        self.assertIsNotNone(self.ask("0.9.9", kind="Windows", body=flow)[0])

    def test_command(self):
        self.assertTrue(update.command("Mac", "/Users/a b/HF-Terrain-Lab/HF-Terrain-Lab").startswith("cd '/Users/a b' && curl"))
        self.assertTrue(update.command("Linux", "/opt/other/HF-Terrain-Lab").startswith("cd ~ && curl"))


if __name__ == "__main__":
    unittest.main()
