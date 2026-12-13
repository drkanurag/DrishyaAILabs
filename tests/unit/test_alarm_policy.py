import pytest

from backend.services.alarm_policy import (
    CHATTERING_MINIMUM_ACTIVATIONS,
    crossed_threshold,
)


def test_crossing_fires_once_at_the_threshold():
    assert crossed_threshold(2, 3, 3) is True
    assert crossed_threshold(3, 4, 3) is False


def test_crossing_handles_a_jump_past_the_threshold():
    assert crossed_threshold(8, 11, 10) is True
    assert crossed_threshold(10, 12, 10) is False


def test_crossing_rejects_invalid_counts():
    with pytest.raises(ValueError):
        crossed_threshold(1, 2, 0)
    with pytest.raises(ValueError):
        crossed_threshold(-1, 2, 3)
    with pytest.raises(ValueError):
        crossed_threshold(5, 4, 3)


def test_chattering_default_is_three_activations():
    assert CHATTERING_MINIMUM_ACTIVATIONS == 3
