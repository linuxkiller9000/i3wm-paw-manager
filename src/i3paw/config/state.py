"""Noticing that a file changed underneath the app.

The app reads a config, shows it, and later writes it back. If something else
touched the file in between (the user in vim, another tool, a package update),
writing the stale buffer would silently undo their edit. So every read is
fingerprinted and every write is checked against that fingerprint.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class FileState:
    sha256: str
    size: int
    mtime_ns: int

    def matches(self, other: "FileState | None") -> bool:
        return other is not None and self == other


def capture(path: str | Path) -> FileState | None:
    p = Path(path)
    try:
        data = p.read_bytes()
        st = p.stat()
    except FileNotFoundError:
        return None
    return FileState(hashlib.sha256(data).hexdigest(), st.st_size, st.st_mtime_ns)


class ConflictError(RuntimeError):
    """The file on disk is not the file the app thinks it is."""

    def __init__(self, path: str | Path, expected: FileState | None, actual: FileState | None) -> None:
        self.path = Path(path)
        self.expected = expected
        self.actual = actual
        if actual is None:
            reason = "the file was deleted"
        elif expected is None:
            reason = "the file appeared on disk"
        else:
            reason = "the file was changed by something else"
        super().__init__(f"{self.path}: {reason}")


def assert_unchanged(path: str | Path, expected: FileState | None) -> FileState | None:
    """Raise ``ConflictError`` unless the file still matches ``expected``."""
    actual = capture(path)
    if expected is None:
        if actual is not None:
            raise ConflictError(path, expected, actual)
        return actual
    if actual is None or actual.sha256 != expected.sha256:
        raise ConflictError(path, expected, actual)
    return actual
