"""Applying a change: validate, back up, write, record, reload, verify, roll back.

The order is the point. Nothing reaches the real file until it has passed
validation, the original is backed up before the first byte is written, and
every failure after the write puts the previous bytes back and records that it
did. A config that fails to reload is never left on disk.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .atomic import write_bytes_atomic
from .backup import BakResult, Commit, Guard
from .diff import unified
from .state import FileState, assert_unchanged, capture


class ValidationError(RuntimeError):
    """The candidate config is not valid for its tool."""


@dataclass
class Step:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class ApplyResult:
    ok: bool
    path: Path
    steps: list[Step] = field(default_factory=list)
    commit: Commit | None = None
    bak: BakResult | None = None
    reason: str = ""

    @property
    def stage(self) -> str:
        for step in self.steps:
            if not step.ok:
                return step.name
        return "done"


@dataclass
class Preview:
    path: Path
    before: str
    after: str
    diff: str


def preview(path: str | Path, new_text: str, *, old_text: str | None = None) -> Preview:
    target = Path(path)
    before = old_text if old_text is not None else target.read_text(encoding="utf-8", errors="surrogateescape")
    return Preview(target, before, new_text, unified(before, new_text, str(target)))


def apply_change(
    path: str | Path,
    new_text: str,
    *,
    guard: Guard,
    expected: FileState | None = None,
    validator: Callable[[bytes], None] | None = None,
    reload: Callable[[], None] | None = None,
    verify: Callable[[], None] | None = None,
    summary: str = "",
) -> ApplyResult:
    """Write ``new_text`` to ``path`` with the full safety pipeline."""
    target = Path(path)
    data = new_text.encode("utf-8")
    result = ApplyResult(ok=False, path=target)

    # 1. The file must still be the one we read.
    try:
        assert_unchanged(target, expected)
    except Exception as exc:  # ConflictError and friends
        result.steps.append(Step("check", False, str(exc)))
        result.reason = str(exc)
        return result
    result.steps.append(Step("check", True))

    try:
        previous = target.read_bytes()
    except FileNotFoundError:
        result.steps.append(Step("read", False, "the file does not exist"))
        result.reason = "the file does not exist"
        return result
    result.steps.append(Step("read", True))

    # 2. Validate the candidate before touching anything.
    if validator is not None:
        try:
            validator(data)
        except Exception as exc:
            result.steps.append(Step("validate", False, str(exc)))
            result.reason = str(exc)
            return result
    result.steps.append(Step("validate", True))

    # 3. Back up the original, once, before the first write.
    bak = guard.ensure_bak(target)
    result.bak = bak
    if bak.reason == "source missing":
        result.steps.append(Step("backup", False, "source missing"))
        result.reason = "source missing"
        return result
    result.steps.append(Step("backup", True, bak.reason))

    # 4. Write.
    write_bytes_atomic(target, data)
    result.steps.append(Step("write", True))

    # 5. Record the applied state.
    message = summary or f"{target.name}: change"
    result.commit = guard.record(target, message)
    result.steps.append(Step("record", True, result.commit.short if result.commit else "no change"))

    # 6. Reload and verify, rolling back on failure.
    for name, hook in (("reload", reload), ("verify", verify)):
        if hook is None:
            continue
        try:
            hook()
        except Exception as exc:
            result.steps.append(Step(name, False, str(exc)))
            write_bytes_atomic(target, previous)
            guard.record(target, f"rollback: {target.name} after failed {name}")
            if reload is not None:
                try:
                    reload()
                except Exception:
                    pass
            result.reason = f"{name} failed, previous config restored: {exc}"
            return result
        result.steps.append(Step(name, True))

    result.ok = True
    return result


def check_conflict(path: str | Path, expected: FileState | None) -> None:
    """Raise if the file moved on since ``expected`` was captured."""
    assert_unchanged(path, expected)


def current_state(path: str | Path) -> FileState | None:
    return capture(path)
