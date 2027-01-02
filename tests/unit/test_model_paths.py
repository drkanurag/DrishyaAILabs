"""Verify every real service/app model path passes strict registry verification."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from services.alarm_type_service import main as alarm_type_service
from services.severity_service import main as severity_service
from src.alarm_pipeline import resolve_project_paths
from src.model_loader import verify_model_artifact

ROOT = Path(__file__).resolve().parents[2]


def _extract_model_path(py_file: Path) -> Path:
    tree = ast.parse(py_file.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "MODEL_PATH":
                    parts = []
                    cur = node.value
                    while isinstance(cur, ast.BinOp) and isinstance(cur.op, ast.Div):
                        if isinstance(cur.right, ast.Constant) and isinstance(cur.right.value, str):
                            parts.append(cur.right.value)
                        cur = cur.left
                    return ROOT.joinpath(*reversed(parts))
    raise AssertionError(f"MODEL_PATH not found in {py_file}")


@pytest.mark.parametrize(
    "label,path",
    [
        ("alarm_type_service", alarm_type_service.MODEL_PATH),
        ("severity_service", severity_service.MODEL_PATH),
        ("external_app", _extract_model_path(ROOT / "app" / "external_app.py")),
        ("alarm_pipeline", resolve_project_paths()["model"]),
    ],
)
def test_real_model_paths_pass_registry_verification(label: str, path: Path) -> None:
    meta = verify_model_artifact(path)
    assert meta["artifact_sha256"], f"{label} entry missing artifact_sha256"


def test_retired_legacy_best_model_is_removed_and_rejected_if_present() -> None:
    legacy_path = ROOT / "models" / "best_model.joblib"
    assert not legacy_path.exists()
    with pytest.raises(ValueError, match="outside"):
        verify_model_artifact(legacy_path)
