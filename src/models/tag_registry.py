"""Deterministic tag-to-alarm-type registry (replaces unnecessary ML for deterministic mappings)."""

from __future__ import annotations

import re

PREFIX_MAP: dict[str, str] = {
    "PI": "Pressure",
    "PT": "Pressure",
    "PC": "Pressure",
    "PD": "Pressure",
    "LI": "Level",
    "LT": "Level",
    "LC": "Level",
    "FI": "Flow",
    "FT": "Flow",
    "FC": "Flow",
    "FIC": "Flow",
    "TI": "Temperature",
    "TT": "Temperature",
    "TC": "Temperature",
    "TIC": "Temperature",
}


def resolve_alarm_type(tag_name: str, fallback: str = "Others") -> dict[str, str | bool]:
    """Resolve alarm type deterministically from ISA-style tag prefix when known."""
    cleaned = tag_name.strip().upper()
    match = re.match(r"^([A-Z]{2,4})[-_0-9]", cleaned)
    if match:
        prefix = match.group(1)
        # Check longest prefix first
        for key in sorted(PREFIX_MAP.keys(), key=len, reverse=True):
            if prefix.startswith(key):
                return {
                    "alarm_type": PREFIX_MAP[key],
                    "resolution_method": "deterministic_tag_registry",
                    "matched_prefix": key,
                    "is_uncertain": False,
                }
    return {
        "alarm_type": fallback,
        "resolution_method": "fallback_default",
        "matched_prefix": "",
        "is_uncertain": True,
    }
