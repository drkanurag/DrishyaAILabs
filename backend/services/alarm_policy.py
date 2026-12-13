"""Shared alarm policy defaults and threshold-crossing helpers.

The defaults are simulation values. Site-specific values are stored in the
existing ``policies`` table; this module only centralises the numbers and the
crossing rule so ingestion, analytics and notifications agree.
"""

from __future__ import annotations

CHATTERING_WINDOW_MINUTES = 30
CHATTERING_MINIMUM_ACTIVATIONS = 3

FLOOD_WINDOW_MINUTES = 10
FLOOD_ENTRY_ACTIVATIONS = 10
FLOOD_EXIT_ACTIVATIONS = 5


def crossed_threshold(previous_count: int, current_count: int, threshold: int) -> bool:
    """Return True only when a count moves from below to at or above a threshold.

    A count that jumps past the threshold still crosses it, and a count that
    stays above it does not cross it again. That prevents duplicate alerts.
    """
    if threshold < 1:
        raise ValueError("threshold must be at least 1")
    if previous_count < 0 or current_count < 0:
        raise ValueError("counts must not be negative")
    if current_count < previous_count:
        raise ValueError("current count must not be below the previous count")
    return previous_count < threshold <= current_count
