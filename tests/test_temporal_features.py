"""Tests for point-in-time alarm feature construction."""

from __future__ import annotations

import unittest

import pandas as pd

from src.features.chattering_features import build_chattering_features
from src.features.flood_features import build_flood_features


class TestPointInTimeFeatures(unittest.TestCase):
    def setUp(self) -> None:
        self.events = pd.DataFrame(
            [
                {"occurred_at": "2025-01-01 10:00:00", "tag_name": "P-204", "asset_id": "Pump", "console_id": "CR-1", "is_chattering": 0},
                {"occurred_at": "2025-01-01 10:04:00", "tag_name": "P-204", "asset_id": "Pump", "console_id": "CR-1", "is_chattering": 1},
                {"occurred_at": "2025-01-01 10:05:00", "tag_name": "T-301", "asset_id": "Pump", "console_id": "CR-1", "is_chattering": 0},
                {"occurred_at": "2025-01-01 10:20:00", "tag_name": "P-204", "asset_id": "Pump", "console_id": "CR-1", "is_chattering": 1},
            ]
        )
        self.cutoff = pd.Timestamp("2025-01-01 10:10:00")

    def test_no_future_event_leakage(self) -> None:
        features = build_chattering_features(self.events, self.cutoff, "P-204", "Pump")
        self.assertEqual(features["repeat_5m"], 0)
        self.assertEqual(features["repeat_10m"], 2)
        self.assertEqual(features["repeat_30m"], 2)
        self.assertEqual(features["unique_tags_asset"], 2)

    def test_flood_features_are_trailing_windows(self) -> None:
        features = build_flood_features(self.events, self.cutoff, asset_id="Pump")
        self.assertEqual(features["flood_intensity_10m"], 3)
        self.assertEqual(features["unique_alarm_tags_10m"], 2)


if __name__ == "__main__":
    unittest.main()
