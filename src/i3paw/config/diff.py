"""Unified diffs for the preview shown before anything is written."""

from __future__ import annotations

import difflib


def unified(old: str, new: str, path: str = "", context: int = 3) -> str:
    """A readable diff of two config texts."""
    old_lines = old.splitlines(keepends=True)
    new_lines = new.splitlines(keepends=True)
    label = path or "config"
    diff = difflib.unified_diff(
        old_lines,
        new_lines,
        fromfile=f"{label} (now)",
        tofile=f"{label} (after)",
        n=context,
    )
    return "".join(diff)


def changed_lines(old: str, new: str) -> int:
    """How many lines the change touches. Used to warn on surprising edits."""
    old_lines = old.splitlines()
    new_lines = new.splitlines()
    count = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=old_lines, b=new_lines).get_opcodes():
        if tag != "equal":
            count += max(i2 - i1, j2 - j1)
    return count
