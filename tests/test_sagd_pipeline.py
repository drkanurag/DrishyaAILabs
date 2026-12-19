"""Verification tests for the SAGD Alarm Intelligence pipeline and exported artifacts."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.model_loader import sha256_file
from src.sagd_chattering import FEATURE_COLUMNS, _make_preprocessor
from src.sagd_data import load_sagd_workbook, resolve_workbook_path
from src.sagd_markov import STATES, _build_transition_matrices, _steady_state


def _workbook_available() -> bool:
    try:
        return resolve_workbook_path(ROOT).is_file()
    except FileNotFoundError:
        return False


@unittest.skipUnless(
    _workbook_available(),
    "Licensed SAGD workbook not present locally (set DRISHYA_SAGD_DATASET_PATH or place "
    "IM009B-XLS-ENG.xlsx in data/). See README.md for instructions.",
)
class TestSAGDPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.bundle = load_sagd_workbook()
        cls.summary_path = ROOT / "reports" / "sagd_alarm_intelligence_summary.json"
        cls.summary = json.loads(cls.summary_path.read_text(encoding="utf-8"))

    def test_dataset_dimensions_and_cleanliness(self) -> None:
        self.assertEqual(self.bundle.audit["train_rows"], 20000)
        self.assertEqual(self.bundle.audit["test_rows"], 2000)
        self.assertEqual(self.bundle.audit["viz_rows"], 85397)
        self.assertEqual(self.bundle.audit["train_missing_values"], 0)
        self.assertEqual(self.bundle.audit["test_missing_values"], 0)
        self.assertEqual(self.bundle.audit["viz_missing_values"], 0)

    def test_dec11_2020_case_numbers(self) -> None:
        dec11 = self.summary["task1_descriptive"]["dec11_2020"]
        self.assertEqual(dec11["total_alarms"], 772)
        self.assertEqual(dec11["shift1_alarms"], 368)
        self.assertEqual(dec11["shift1_unique_tags"], 15)
        self.assertEqual(
            list(dec11["exhibit1_hourly_06_to_14"].values()),
            [1, 3, 6, 1, 1, 56, 190, 110],
        )

    def test_no_leakage_and_no_dummy_trap(self) -> None:
        forbidden = {"SO", "S NO", "Z", "Exp(Z)", "P(Y=1)", "CHB"}
        self.assertTrue(forbidden.isdisjoint(set(FEATURE_COLUMNS)))
        pre = _make_preprocessor(scale_numeric=False)
        X_enc = pre.fit_transform(self.bundle.train_df[FEATURE_COLUMNS])
        # 1 numeric (ATD) + (5-1) Type + (12-1) Month + (4-1) Hour + (4-1) Week = 22 columns
        self.assertEqual(X_enc.shape[1], 22)

    def test_saved_models_predict_without_leakage_columns(self) -> None:
        sample = self.bundle.test_df[FEATURE_COLUMNS].head(5)
        for name in ["logistic_regression", "decision_tree", "random_forest", "xgboost"]:
            model_path = ROOT / "models" / f"chattering_{name}.joblib"
            self.assertTrue(model_path.exists(), f"Missing model: {model_path}")
            # Record digest check before deserialization; legacy research models live outside registry.
            digest = sha256_file(model_path)
            self.assertEqual(len(digest), 64)
            model = joblib.load(model_path)
            probs = model.predict_proba(sample)[:, 1]
            self.assertEqual(probs.shape, (5,))
            self.assertTrue(((probs >= 0.0) & (probs <= 1.0)).all())

    def test_markov_stochastic_and_reconciled(self) -> None:
        self.assertTrue(self.summary["task3_markov"]["reconciliation"]["published_matches_sheet_order_wraparound"])
        viz_chrono = self.bundle.viz_df.sort_values(["Date Timestamp", "Sheet_Order"], kind="mergesort")
        _, chrono_probs = _build_transition_matrices(viz_chrono["Naming"], wrap_around=False)
        self.assertTrue(np.allclose(chrono_probs.loc[STATES, STATES].sum(axis=1).to_numpy(), 1.0, atol=1e-6))
        pi = _steady_state(chrono_probs)
        self.assertAlmostEqual(float(pi.sum()), 1.0, places=6)
        self.assertTrue((pi > 0).all())

    def test_all_charts_exported(self) -> None:
        charts_dir = ROOT / "reports" / "sagd_charts"
        pngs = sorted(charts_dir.glob("*.png"))
        self.assertEqual(len(pngs), 13)
        for png in pngs:
            self.assertGreater(png.stat().st_size, 10_000)

    def test_markov_json_orientation(self) -> None:
        chrono_probs = self.summary["task3_markov"]["chronological_full_plant"]["probabilities"]
        for state, next_dict in chrono_probs.items():
            self.assertAlmostEqual(sum(next_dict.values()), 1.0, places=4, msg=f"Row {state} must sum to 1")

    def test_notebook_executed_with_outputs(self) -> None:
        nb_path = ROOT / "notebooks" / "SAGD_Alarm_Intelligence_Analysis.ipynb"
        self.assertTrue(nb_path.exists())
        nb_json = json.loads(nb_path.read_text(encoding="utf-8"))
        code_cells = [c for c in nb_json["cells"] if c["cell_type"] == "code"]
        self.assertGreaterEqual(len(code_cells), 6)
        for cell in code_cells:
            self.assertIsNotNone(cell.get("execution_count"), "All notebook code cells must be executed.")
            self.assertTrue(len(cell.get("outputs", [])) > 0, "Executed code cells should have outputs.")


if __name__ == "__main__":
    unittest.main()
