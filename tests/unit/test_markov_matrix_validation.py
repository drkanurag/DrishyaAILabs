"""Regression tests for Finding 16: strict Markov matrix count/probability validation."""

from __future__ import annotations

import pandas as pd
import pytest

from src.sagd_data import validate_markov_matrices


def _valid():
    states = ["A", "B"]
    counts = pd.DataFrame([[4, 6], [5, 5]], index=states, columns=states)
    probs = pd.DataFrame([[0.4, 0.6], [0.5, 0.5]], index=states, columns=states)
    return counts, probs, states


def test_accepts_valid_markov_matrices() -> None:
    counts, probs, states = _valid()
    c_out, p_out = validate_markov_matrices(counts, probs, states)
    assert pd.api.types.is_integer_dtype(c_out.dtypes.iloc[0])
    assert float(p_out.sum(axis=1).iloc[0]) == pytest.approx(1.0)


def test_rejects_out_of_range_probabilities_even_if_row_sums_to_one() -> None:
    counts, probs, states = _valid()
    probs.iloc[0] = [-0.2, 1.2]
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        validate_markov_matrices(counts, probs, states)


def test_rejects_fractional_or_negative_counts() -> None:
    counts, probs, states = _valid()
    counts_frac = counts.astype(float)
    counts_frac.iloc[0, 0] = 3.5
    with pytest.raises(ValueError, match="non-negative integers"):
        validate_markov_matrices(counts_frac, probs, states)

    counts_neg = counts.copy()
    counts_neg.iloc[0, 0] = -1
    with pytest.raises(ValueError, match="non-negative integers"):
        validate_markov_matrices(counts_neg, probs, states)


def test_rejects_duplicate_state_labels() -> None:
    counts = pd.DataFrame([[1, 1], [1, 1]], index=["A", "A"], columns=["A", "A"])
    probs = pd.DataFrame([[0.5, 0.5], [0.5, 0.5]], index=["A", "A"], columns=["A", "A"])
    with pytest.raises(ValueError, match="unique"):
        validate_markov_matrices(counts, probs, ["A", "A"])
