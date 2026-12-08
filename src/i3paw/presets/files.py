"""Writing a preset's files, and putting them back.

This is the one place a file-based adapter writes, so every preset write has the
same guarantees the single-file path already had: the original is kept as `.bak`
once and never again, the bytes are written to a temp file in the same directory
and renamed, and each file gets one commit in the local history.

A write is all or nothing. If the third of four files fails, the first two are
put back before the error leaves this module, so the transaction is never left
guessing how far a write got.
"""

from __future__ import annotations

from pathlib import Path

from ..config.atomic import write_bytes_atomic
from ..config.backup import Guard
from .adapter import Plan, PresetError, Written


def write(plan: Plan, guard: Guard) -> Written:
    """Write every changed file in a plan, in the order the plan lists them."""
    written = Written(adapter=plan.adapter)
    try:
        for edit in plan.edits:
            if not edit.changed:
                continue
            if edit.path in written.files:
                raise PresetError(f"{edit.path} is edited twice in one plan")
            bak = guard.ensure_bak(edit.path)
            if bak.reason == "source missing":
                raise PresetError(f"{edit.path} does not exist, so there is nothing to change")
            written.previous[edit.path] = edit.before
            write_bytes_atomic(edit.path, edit.after.encode("utf-8"))
            written.files.append(edit.path)
            written.bak.append(bak)
            commit = guard.record(edit.path, edit.summary or f"{edit.path.name}: preset")
            if commit is not None:
                written.commits.append(commit)
    except Exception:
        # put back what this write already did, then let the caller see why
        restore(written, guard, reason=f"partial write of {plan.adapter}")
        raise
    return written


def restore(written: Written, guard: Guard, *, reason: str = "a later step failed") -> None:
    """Put every file back the way it was, newest write first.

    The restore is recorded like any other change, so the local history shows
    both the preset and its undo rather than pretending nothing happened.
    """
    for path in reversed(written.files):
        before = written.previous.get(path)
        if before is None:
            continue
        write_bytes_atomic(Path(path), before.encode("utf-8"))
        guard.record(Path(path), f"rollback: {path.name} after {reason}")
    written.notes.append(f"restored {len(written.files)} file(s) after {reason}")
