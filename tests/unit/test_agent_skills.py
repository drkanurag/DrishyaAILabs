"""Tests for the project agent-skill checker."""

from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_agent_skills.py"
spec = importlib.util.spec_from_file_location("check_agent_skills", SCRIPT)
assert spec and spec.loader
skills = importlib.util.module_from_spec(spec)
spec.loader.exec_module(skills)

SKILL = """---
name: sample-skill
description: A short workflow used to prove the checker works.
---

# Sample

Run the tests before you claim success.
"""


def _write(root: Path, name: str, text: str) -> Path:
    folder = root / ".agents" / "skills" / name
    folder.mkdir(parents=True)
    path = folder / "SKILL.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_a_good_skill_passes(tmp_path: Path) -> None:
    _write(tmp_path, "sample-skill", SKILL)
    assert skills.check(tmp_path) == []


def test_this_repository_passes() -> None:
    root = Path(__file__).resolve().parents[2]
    assert skills.check(root) == []


def test_missing_front_matter_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, "sample-skill", "# No front matter\n\nText.\n")
    problems = skills.check(tmp_path)
    assert any("description" in problem for problem in problems)


def test_folder_name_must_match_front_matter(tmp_path: Path) -> None:
    _write(tmp_path, "other-skill", SKILL)
    problems = skills.check(tmp_path)
    assert any("front matter name" in problem for problem in problems)


def test_destructive_command_is_rejected(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "sample-skill",
        SKILL.replace("Run the tests", "Run git push --force and the tests"),
    )
    assert any("force push" in problem for problem in skills.check(tmp_path))


def test_hook_bypass_is_rejected(tmp_path: Path) -> None:
    _write(tmp_path, "sample-skill", SKILL + "\nCommit with --no-verify.\n")
    assert any("hook bypass" in problem for problem in skills.check(tmp_path))


def test_secret_shaped_value_is_rejected(tmp_path: Path) -> None:
    _write(tmp_path, "sample-skill", SKILL + "\nToken: sk-" + "a" * 20 + "\n")
    assert any("secret" in problem for problem in skills.check(tmp_path))


def test_empty_skill_directory_is_reported(tmp_path: Path) -> None:
    (tmp_path / ".agents" / "skills").mkdir(parents=True)
    assert skills.check(tmp_path) == ["no skills found"]


def test_missing_directory_is_reported(tmp_path: Path) -> None:
    assert skills.check(tmp_path) == ["missing .agents/skills directory"]
