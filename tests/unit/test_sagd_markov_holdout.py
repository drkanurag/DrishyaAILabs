import unittest

import pandas as pd

from src.sagd_markov import _chronological_holdout


class MarkovHoldoutTests(unittest.TestCase):
    def test_ties_split_and_training_frequency(self):
        df = pd.DataFrame(
            {
                "Date Timestamp": pd.to_datetime(
                    ["2020-01-01"] * 2 + list(pd.date_range("2020-01-02", periods=9))
                ),
                "Naming": ["Pressure", "Flow"] + ["Level"] * 7 + ["Pressure"] * 2,
            }
        )
        counts, _, evaluation = _chronological_holdout(df)
        self.assertEqual(int(counts.to_numpy().sum()), 6)
        self.assertEqual(evaluation["train_pairs"], 6)
        self.assertEqual(evaluation["transitions_evaluated"], 1)
        self.assertEqual(evaluation["frequency_baseline_state"], "Level")
        self.assertEqual(evaluation["frequency_baseline_accuracy"], 0.0)
        self.assertEqual(evaluation["persistence_rate"], 1.0)

    def test_row_flag_preserves_duplicate_and_ambiguous_rows(self):
        from src.sagd_data import _normalise_viz_sheet

        row = {
            "Date Timestamp": "2020-01-01 00:00:00",
            "TagName": "TAG-1",
            "Severity": 2,
            "Grouping of Alarms": "Miscellaneous",
            "Naming": "Level",
        }
        history = _normalise_viz_sheet(
            pd.DataFrame([row, row, {**row, "Naming": "Pressure"}])
        )
        self.assertEqual(history["Sheet_Order"].tolist(), [0, 1, 2])
        self.assertEqual(history["Is_Exact_Repeat"].tolist(), [False, True, False])
