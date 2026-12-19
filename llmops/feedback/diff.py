"""Sentence-level corrections between the AI draft and the human version (handbook §12.3)."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from evaluation.metrics import edit_ratio, numbers

__all__ = ["corrections", "edit_ratio", "sentences", "changes_numbers"]


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text or "") if s.strip()]


def corrections(generated: str, published: str) -> list[dict]:
    a, b = sentences(generated), sentences(published)
    sm = SequenceMatcher(a=a, b=b, autojunk=False)
    out = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        out.append({"op": op, "before": " ".join(a[i1:i2]), "after": " ".join(b[j1:j2])})
    return out


def changes_numbers(before: str, after: str) -> bool:
    """True when the human changed, added or removed a number."""
    return numbers(before) != numbers(after)
