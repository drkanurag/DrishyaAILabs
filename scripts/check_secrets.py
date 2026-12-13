"""Fail when detect-secrets finds a secret that the baseline does not allow.

Usage: python scripts/check_secrets.py /tmp/secrets.json .secrets.baseline

A finding passes only when the baseline has an audited entry with the same
file, hashed secret and detector, and that entry is marked ``is_secret: false``.
The script prints the path, line and detector of every new finding, but never
the secret value.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def _key(finding: dict) -> tuple[str, str, str]:
    return (
        str(finding["filename"]).replace("\\", "/"),
        finding["hashed_secret"],
        finding["type"],
    )


def main(scan_path: str, baseline_path: str) -> int:
    scan = json.loads(Path(scan_path).read_text(encoding="utf-8"))
    baseline = json.loads(Path(baseline_path).read_text(encoding="utf-8"))
    allowed = {
        _key(finding)
        for findings in baseline.get("results", {}).values()
        for finding in findings
        if finding.get("is_secret") is False
    }
    new = [
        finding
        for findings in scan.get("results", {}).values()
        for finding in findings
        if _key(finding) not in allowed
    ]
    if not new:
        print("No new secrets found.")
        return 0
    print(f"New secret findings: {len(new)}")
    for finding in new:
        print(
            f"- {finding['filename']}:{finding.get('line_number')} "
            f"({finding['type']}). Audit it, then add it to .secrets.baseline "
            "only if it is not a secret."
        )
    return 1


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1], sys.argv[2]))
