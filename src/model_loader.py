"""Verified artifact loading for serialized scikit-learn/joblib models.

Pickle-based ``joblib.load`` can execute arbitrary code if a model file is
tampered with. Every load must validate that:
1. The target path resolves inside an allowed directory (default: ``models/registry``).
2. The file has an entry in ``models/registry/registry.json`` with a recorded SHA-256.
3. The file's current SHA-256 digest matches the recorded digest before deserialization.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import joblib

ROOT = Path(__file__).resolve().parents[1]
REGISTRY_DIR = ROOT / "models" / "registry"
REGISTRY_PATH = REGISTRY_DIR / "registry.json"


def sha256_file(path: Path) -> str:
    """Compute the streaming SHA-256 hex digest of a binary file."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_registry_entries(registry_path: Path = REGISTRY_PATH) -> list[dict[str, Any]]:
    if not registry_path.is_file():
        raise FileNotFoundError(f"Model registry not found: {registry_path}")
    data = json.loads(registry_path.read_text(encoding="utf-8"))
    models = data.get("models")
    if not isinstance(models, list):
        raise ValueError("Model registry manifest is missing a valid 'models' list.")
    return models


def verify_model_artifact(
    artifact_path: Path | str,
    *,
    registry_path: Path = REGISTRY_PATH,
    allowed_dir: Path | None = REGISTRY_DIR,
    root_dir: Path = ROOT,
) -> dict[str, Any]:
    """Validate path containment and SHA-256 against the model registry.

    Returns the matching registry metadata dictionary on success; raises
    ``ValueError`` or ``FileNotFoundError`` otherwise.
    """
    resolved_root = root_dir.resolve()
    resolved_path = Path(artifact_path).resolve()

    if allowed_dir is not None:
        resolved_allowed = allowed_dir.resolve()
        try:
            resolved_path.relative_to(resolved_allowed)
        except ValueError as exc:
            raise ValueError(
                f"Refusing to load model artifact outside {resolved_allowed}: {resolved_path}"
            ) from exc

    if not resolved_path.is_file():
        raise FileNotFoundError(f"Model artifact not found: {resolved_path}")

    try:
        rel_posix = resolved_path.relative_to(resolved_root).as_posix()
    except ValueError as exc:
        raise ValueError(
            f"Refusing to load model artifact outside repository root: {resolved_path}"
        ) from exc

    entries = _load_registry_entries(registry_path)
    match = next(
        (m for m in entries if str(m.get("artifact_path", "")).replace("\\", "/") == rel_posix),
        None,
    )
    if match is None:
        raise ValueError(
            f"Model artifact is not registered in {registry_path.name}: {rel_posix}"
        )

    expected_sha = match.get("artifact_sha256")
    if not expected_sha or not isinstance(expected_sha, str):
        raise ValueError(
            f"Model registry entry for {rel_posix} has no recorded artifact_sha256."
        )

    actual_sha = sha256_file(resolved_path)
    if actual_sha != expected_sha.lower():
        raise ValueError(
            f"SHA-256 mismatch for {rel_posix}: expected {expected_sha}, got {actual_sha}."
        )
    return match


def load_verified_joblib(
    artifact_path: Path | str,
    *,
    registry_path: Path = REGISTRY_PATH,
    allowed_dir: Path | None = REGISTRY_DIR,
    root_dir: Path = ROOT,
) -> Any:
    """Verify SHA-256 against the registry manifest, then deserialize with joblib."""
    verify_model_artifact(
        artifact_path,
        registry_path=registry_path,
        allowed_dir=allowed_dir,
        root_dir=root_dir,
    )
    return joblib.load(Path(artifact_path).resolve())
