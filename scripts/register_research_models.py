"""Record SHA-256 digests of research-only joblib artifacts in the model registry.

Re-run after every retrain: the digest changes whenever the file does, and the
verified loader refuses a file whose digest no longer matches.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.model_loader import REGISTRY_PATH, ROOT, sha256_file  # noqa: E402

NAMES = ("decision_tree", "logistic_regression", "random_forest", "xgboost")


def main() -> None:
    data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    models = [
        m
        for m in data["models"]
        if not str(m.get("model_name", "")).startswith("sagd_research_")
    ]
    for name in NAMES:
        artifact = ROOT / "models" / f"chattering_{name}.joblib"
        if not artifact.is_file():
            raise SystemExit(f"Missing research artifact: {artifact}")
        models.append(
            {
                "model_name": f"sagd_research_{name}",
                "model_version": "research",
                "algorithm": name,
                "artifact_path": artifact.relative_to(ROOT).as_posix(),
                "artifact_sha256": sha256_file(artifact),
                "training_dataset": "SAGD workbook (not committed; see dataset manifest)",
                "feature_schema": [],
                "deployment_status": "RESEARCH_ONLY",
                "status": "RESEARCH_ONLY",
                "operational": False,
                "registered_at": datetime.now(timezone.utc).isoformat(),
            }
        )
    data["models"] = models
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    REGISTRY_PATH.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
