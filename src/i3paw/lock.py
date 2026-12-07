"""One writer at a time.

Two copies of the app editing the same file is how a config gets a change
written over a change. The lock is advisory and held for the life of the
process; a second instance is told to stand down rather than queue.
"""

from __future__ import annotations

from pathlib import Path

try:  # POSIX
    import fcntl
except ImportError:  # pragma: no cover - not our target platform
    fcntl = None  # type: ignore[assignment]


class AlreadyRunning(RuntimeError):
    pass


class InstanceLock:
    """An exclusive lock file under the app's data directory."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._handle = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self.path, "a+")
        if fcntl is None:  # pragma: no cover
            self._handle = handle
            return True
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle is None:
            return
        try:
            if fcntl is not None:
                fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
        finally:
            self._handle.close()
            self._handle = None

    def __enter__(self) -> "InstanceLock":
        if not self.acquire():
            raise AlreadyRunning(f"another copy of the app holds {self.path}")
        return self

    def __exit__(self, *exc_info) -> None:
        self.release()
