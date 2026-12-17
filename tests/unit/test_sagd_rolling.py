import unittest
from datetime import datetime, timedelta

from backend.services.sagd_windows import repeated_episodes, rolling_floods


class HistoricalWindowsTests(unittest.TestCase):
    def setUp(self):
        self.t = datetime(2020, 1, 1)

    def at(self, seconds):
        return self.t + timedelta(seconds=seconds)

    def test_flood_uses_peak_and_expiration_not_average(self):
        result = rolling_floods(
            [self.at(t) for t in [0, 599, 599, 599, 1400]],
            timedelta(minutes=10),
            2,
            self.t,
            self.at(1800),
        )
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0], (self.at(599), self.at(1199), 4))

    def test_flood_sorted_scan_matches_unsorted_safe_path(self):
        times = [self.at(t) for t in [0, 599, 599, 599, 1400]]
        expected = rolling_floods(
            times, timedelta(minutes=10), 2, self.t, self.at(1800)
        )
        self.assertEqual(
            rolling_floods(
                times,
                timedelta(minutes=10),
                2,
                self.t,
                self.at(1800),
                sorted_times=True,
            ),
            expected,
        )

    def test_repetition_finds_cross_bucket_ties(self):
        result = repeated_episodes(
            [self.at(t) for t in [55, 61, 61, 64, 200]], timedelta(seconds=60), 3
        )
        self.assertEqual(result, (1, 4, 4))


if __name__ == "__main__":
    unittest.main()
