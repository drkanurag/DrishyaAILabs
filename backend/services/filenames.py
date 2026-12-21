"""Sanitise a user-supplied upload filename before it is stored as provenance."""

from __future__ import annotations

import re
import unicodedata

MAX_LENGTH = 120
UNAVAILABLE = "(filename not supplied)"


def safe_source_name(raw: str | None) -> str | None:
    """Return a basename with no directories, control characters or path punctuation."""
    if not raw:
        return None
    name = raw.replace("\\", "/").rsplit("/", 1)[-1]
    name = unicodedata.normalize("NFKC", name)
    name = "".join(ch for ch in name if ch.isprintable())
    name = re.sub(r'[<>:"|?*]', "", name).strip(" .")
    return name[:MAX_LENGTH] or None
