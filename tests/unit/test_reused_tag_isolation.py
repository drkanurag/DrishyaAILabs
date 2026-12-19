"""Regression test for Finding 03: reused tag names across assets do not share counts."""

from __future__ import annotations

import pandas as pd

from src.features.chattering_features import build_chattering_features


def test_reused_tag_name_across_assets_has_isolated_tag_counts() -> None:
    events = pd.DataFrame(
        [
            {
                "site_id": "s1",
                "asset_id": "ASSET-B",
                "console_id": "C1",
                "tag_name": "PT-101",
                "state": "ACTIVE",
                "occurred_at": "2026-01-01T10:00:00Z",
            },
            {
                "site_id": "s1",
                "asset_id": "ASSET-B",
                "console_id": "C1",
                "tag_name": "PT-101",
                "state": "ACTIVE",
                "occurred_at": "2026-01-01T10:05:00Z",
            },
            {
                "site_id": "s1",
                "asset_id": "ASSET-B",
                "console_id": "C1",
                "tag_name": "PT-101",
                "state": "ACTIVE",
                "occurred_at": "2026-01-01T10:10:00Z",
            },
        ]
    )
    feats_a = build_chattering_features(
        events,
        cutoff="2026-01-01T10:15:00Z",
        tag_name="PT-101",
        asset_id="ASSET-A",
        console_id="C1",
    )
    feats_b = build_chattering_features(
        events,
        cutoff="2026-01-01T10:15:00Z",
        tag_name="PT-101",
        asset_id="ASSET-B",
        console_id="C1",
    )
    assert feats_a["repeat_30m"] == 0
    assert feats_a["asset_alarms_10m"] == 0
    assert feats_a["console_alarms_60m"] == 3
    assert feats_b["repeat_30m"] == 3
    assert feats_b["asset_alarms_10m"] == 2
