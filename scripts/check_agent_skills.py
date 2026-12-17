"""Validate the project agent skills and reject unsafe instructions.

The skill files are plain instructions that a coding agent may follow, so they
are treated as configuration with a small, checked contract:

- each skill lives at ``.agents/skills/<name>/SKILL.md``;
- it starts with YAML front matter that has ``name`` (equal to the folder) and a
  ``description`` of at least 20 characters;
- the body is not empty;
- it does not contain a bypass or destructive command, or an obvious secret.

Usage: ``python scripts/check_agent_skills.py [root]``. Returns 0 when clean
and 1 when a rule fails. It never prints a matched secret value.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SKILL_DIR = Path(".agents") / "skills"
NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SECRET = re.compile(
    r"(sk-[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
)
DANGEROUS = [
    (re.compile(r"git\s+push\s+--force"), "force push"),
    (re.compile(r"git\s+push\s+-f\b"), "force push"),
    (re.compile(r"--no-verify"), "hook bypass"),
    (re.compile(r"git\s+reset\s+--hard\s+origin"), "history overwrite"),
    (re.compile(r"rm\s+-rf\s+/(\s|$)"), "root deletion"),
    (re.compile(r"curl[^\n|]*\|\s*(ba)?sh"), "piped remote shell"),
    (
        re.compile(r"(?i)ignore (all|the) (previous|prior) instructions"),
        "prompt override",
    ),
    (re.compile(r"(?i)disable (the )?(ci|checks|tests|security)"), "control bypass"),
]


def parse(text: str) -> tuple[dict[str, str], str]:
    """Split simple ``key: value`` front matter from the body."""
    if not text.startswith("---"):
        return {}, text
    parts = text.split("\n---", 1)
    if len(parts) != 2:
        return {}, text
    header = parts[0].strip("-").strip()
    meta: dict[str, str] = {}
    for line in header.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip().strip("\"'")
    return meta, parts[1].strip()


def check(root: Path) -> list[str]:
    problems: list[str] = []
    base = root / SKILL_DIR
    if not base.is_dir():
        return [f"missing {SKILL_DIR.as_posix()} directory"]
    for skill in sorted(base.glob("*/SKILL.md")):
        name = skill.parent.name
        text = skill.read_text(encoding="utf-8")
        meta, body = parse(text)
        where = skill.relative_to(root).as_posix()
        if not NAME.match(name):
            problems.append(f"{where}: folder name is not lowercase-with-hyphens")
        if meta.get("name") != name:
            problems.append(f"{where}: front matter name must be {name!r}")
        if len(meta.get("description", "")) < 20:
            problems.append(f"{where}: description is missing or too short")
        if not body:
            problems.append(f"{where}: body is empty")
        for pattern, label in DANGEROUS:
            if pattern.search(text):
                problems.append(f"{where}: contains a blocked pattern ({label})")
        if SECRET.search(text):
            problems.append(f"{where}: contains a value shaped like a secret")
    if not problems and not list(base.glob("*/SKILL.md")):
        problems.append("no skills found")
    return problems


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1]
    problems = check(root)
    if problems:
        print("Agent skill check failed:")
        for problem in problems:
            print("- " + problem)
        return 1
    count = len(list((root / SKILL_DIR).glob("*/SKILL.md")))
    print(f"Agent skill check passed: {count} skill file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
