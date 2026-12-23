"""Reading and writing VOACAP's fixed-width files (tools/aoa_stats.py). VOACAP itself isn't needed."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools"))
import aoa_stats as a  # noqa: E402

# One hour of real VOACAP output, trimmed: the first number column is the MUF, not a frequency we asked for.
HOUR = """
   4.0 14.9  7.1 14.1 28.5  0.0  0.0  0.0  0.0  0.0  0.0  0.0  0.0 FREQ
        1F2  1F2  1F2  1F2   -    -    -    -    -    -    -    -  MODE
        9.6  5.1  7.2  9.6   -    -    -    -    -    -    -    -  TANGLE
       0.50 1.00 0.65 0.00   -    -    -    -    -    -    -    -  MUFday
         46   40   53-1118   -    -    -    -    -    -    -    -  SNR
"""


class Voacap(unittest.TestCase):
    def test_each_band_gets_its_own_column(self):
        (h,) = a._parse(HOUR, 3)
        self.assertEqual(h["FREQ"].tolist(), [7.1, 14.1, 28.5])
        self.assertEqual(h["TANGLE"].tolist(), [5.1, 7.2, 9.6])
        self.assertEqual(h["MUFday"].tolist(), [1.0, 0.65, 0.0])

    def test_numbers_that_touch_are_split_by_column(self):
        (h,) = a._parse(HOUR, 3)
        self.assertEqual(h["SNR"].tolist(), [40.0, 53.0, -1118.0])

    def test_sunspot_number_sits_in_its_columns(self):
        deck = a._deck((42.4, -71.1), (48.5, 10.5), [(11, 10), (11, 170)], [14.15], a.Criteria()).splitlines()
        cards = [line for line in deck if line.startswith("SUNSPOT")]
        self.assertEqual([c[10:15] for c in cards], ["  10.", " 170."])
        self.assertEqual(deck.count("EXECUTE"), 2)


if __name__ == "__main__":
    unittest.main()
