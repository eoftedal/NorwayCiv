"""Unit tests for the Norway-specific pipeline pieces (standard library only)."""

import unittest

from pipeline.build.world import dominant_cover
from pipeline.core.geo import Albers, TransverseMercator
from pipeline.sources.no_ar50 import lookup
from pipeline.sources.no_boundaries import short_name
from pipeline.sources.ssb import carry_forward
from collections import Counter


class TestNorway(unittest.TestCase):
    def test_utm33_matches_known_points(self):
        x, y = TransverseMercator()(10.7522, 59.9139)  # Oslo
        self.assertAlmostEqual(x, 262_560, delta=50)
        self.assertAlmostEqual(y, 6_649_444, delta=50)

    def test_albers_round_trip(self):
        a = Albers()
        lon, lat = a.inverse(*a(18.9553, 69.6492))
        self.assertAlmostEqual(lon, 18.9553, places=6)
        self.assertAlmostEqual(lat, 69.6492, places=6)

    def test_short_name_keeps_first_official_form(self):
        self.assertEqual(short_name("Trondheim - Tråante"), "Trondheim")
        self.assertEqual(short_name("Bergen"), "Bergen")

    def test_carry_forward_sums_merges_and_blanks_splits(self):
        changes = [
            {"old": "0101", "new": "3001", "date": "2020-01-01"}, {"old": "0102", "new": "3001", "date": "2020-01-01"},
            {"old": "3001", "new": "3101", "date": "2024-01-01"},
            {"old": "1504", "new": "1508", "date": "2024-01-01"}, {"old": "1504", "new": "1580", "date": "2024-01-01"},
        ]
        out = carry_forward({"0101": 10, "0102": 5, "1504": 7, "0301": 3}, 2016, changes)
        self.assertEqual(out["3101"], 15)
        self.assertIsNone(out["1508"])
        self.assertIsNone(out["1580"])
        self.assertEqual(out["0301"], 3)

    def test_ar50_lookup_tiles(self):
        ar = {"tile_m": 504_000, "pixel_m": 140, "stride": 3, "per_tile": 1199, "tiles": [3, 3], "x0": -80_000, "y1": 7_960_000}
        self.assertEqual(lookup(ar, -80_000 + 1.5 * 140, 7_960_000 - 1.5 * 140), (0, 0))
        self.assertEqual(lookup(ar, -80_000 + 504_000 + 1.5 * 140, 7_960_000 - 1.5 * 140), (0, 1199))
        self.assertIsNone(lookup(ar, -90_000, 7_000_000))

    def test_dominant_cover(self):
        self.assertEqual(dominant_cover(Counter({23: 40, 42: 60}), 100), 9)  # built-up threshold wins
        self.assertEqual(dominant_cover(Counter({42: 50, 41: 20, 52: 30}), 100), 2)  # conifer forest
        self.assertEqual(dominant_cover(Counter({40: 60, 52: 40}), 100), 3)  # forest of unknown species -> mixed
        self.assertEqual(dominant_cover(Counter({52: 60, 42: 40}), 100), 4)  # heath / open mountain


if __name__ == "__main__":
    unittest.main()
