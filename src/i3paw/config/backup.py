"""Backups and history for every config the app touches.

Two independent safety nets, on purpose:

1. ``<path>.bak`` next to the file. Written once, the first time the app is
   about to change that file, and never again. It is the pristine copy of what
   the app found, so a second backup press cannot destroy the first one. (The
   original code overwrote it on every press, which loses the real original.)
2. A local git repository under ``$XDG_DATA_HOME/i3paw/backup`` that records a
   commit per applied change. Git is optional; when it is missing or switched
   off, timestamped snapshots under ``.../i3paw/snapshots`` do the same job.

The repository does not use a work tree pointing at ``$HOME``. Files are
mirrored into the repo by absolute path (``files/home/you/.config/i3/config``),
so nothing outside the configs can ever be swept in, and configs under ``/etc``
work as well as ones under the home directory.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from .atomic import write_bytes_atomic
from .paths import xdg_data_home


class BackupError(RuntimeError):
    pass


class UndoUnavailable(BackupError):
    pass


@dataclass(frozen=True)
class BakResult:
    path: Path
    created: bool
    reason: str
    created_at: float | None = None


@dataclass(frozen=True)
class Commit:
    sha: str
    summary: str
    timestamp: str

    @property
    def short(self) -> str:
        return self.sha[:7] if self.sha else ""


def _mirror_rel(path: str | Path) -> str:
    """Repo-relative mirror path for an absolute file path."""
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = p.resolve()
    parts = [part for part in p.parts if part not in ("/", os.sep)]
    return "/".join(["files", *parts])


def _stamp() -> str:
    """Unique, sortable: two snapshots in the same second must not collide."""
    now = time.time_ns()
    return f"{time.strftime('%Y%m%dT%H%M%S', time.localtime(now // 1_000_000_000))}.{now % 1_000_000_000:09d}"


class Guard:
    """Backups, history and undo for a set of config files."""

    def __init__(
        self,
        *,
        data_root: str | Path | None = None,
        git: bool = True,
        git_bin: str | None = None,
        env: dict[str, str] | None = None,
        home: str | None = None,
    ) -> None:
        root = Path(data_root) if data_root is not None else xdg_data_home(env, home) / "i3paw"
        self.root = root
        self.repo = root / "backup"
        self.snapshots = root / "snapshots"
        self.git_bin = git_bin or shutil.which("git")
        self.git_enabled = bool(git and self.git_bin)
        self.notes: list[str] = []
        if git and not self.git_bin:
            self.notes.append("git not found; using timestamped snapshots instead")

    def _ensure_root(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

    # -- git plumbing -----------------------------------------------------
    def _git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        if not self.git_bin:
            raise BackupError("git is not available")
        cmd = [
            self.git_bin,
            "-c",
            "user.name=i3paw",
            "-c",
            "user.email=i3paw@localhost",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "core.autocrlf=false",
            *args,
        ]
        proc = subprocess.run(
            cmd,
            cwd=str(self.repo),
            capture_output=True,
            text=True,
        )
        if check and proc.returncode != 0:
            raise BackupError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
        return proc

    def ensure_repo(self) -> Path:
        if not self.git_enabled:
            raise BackupError("git is disabled")
        self._ensure_root()
        if not (self.repo / ".git").is_dir():
            self.repo.mkdir(parents=True, exist_ok=True)
            self._git("init", "--quiet")
            # Only ever add what the app explicitly adds.
            exclude = self.repo / ".git" / "info" / "exclude"
            exclude.parent.mkdir(parents=True, exist_ok=True)
            exclude.write_text("files/**\n", encoding="utf-8")
        return self.repo

    # -- .bak -------------------------------------------------------------
    @staticmethod
    def bak_path(path: str | Path) -> Path:
        return Path(str(path) + ".bak")

    def ensure_bak(self, path: str | Path) -> BakResult:
        """Create ``<path>.bak`` if it does not exist. Never overwrites."""
        source = Path(path)
        bak = self.bak_path(source)
        if bak.exists():
            return BakResult(bak, False, "already present", bak.stat().st_mtime)
        if not source.is_file():
            return BakResult(bak, False, "source missing")
        shutil.copy2(source, bak)
        return BakResult(bak, True, "created", bak.stat().st_mtime)

    def restore_bak(self, path: str | Path, *, message: str | None = None) -> bytes:
        """Put ``.bak`` back over the file, recording the restore."""
        target = Path(path)
        bak = self.bak_path(target)
        if not bak.is_file():
            raise BackupError(f"no backup at {bak}")
        data = bak.read_bytes()
        write_bytes_atomic(target, data)
        self.record(target, message or f"restore: {target.name} from .bak")
        return data

    # -- history ----------------------------------------------------------
    def record(self, path: str | Path, message: str) -> Commit | None:
        """Record the current on-disk contents of ``path``."""
        target = Path(path)
        if not target.is_file():
            raise BackupError(f"cannot record a missing file: {target}")
        data = target.read_bytes()
        if not self.git_enabled:
            self._snapshot(target, data)
            return Commit("", message, time.strftime("%Y-%m-%d %H:%M:%S"))

        self.ensure_repo()
        rel = _mirror_rel(target)
        dest = self.repo / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        write_bytes_atomic(dest, data)
        self._git("add", "-f", "--", rel)
        status = self._git("status", "--porcelain", "--", rel)
        if not status.stdout.strip():
            return None
        self._git("commit", "--quiet", "-m", message, "--", rel)
        sha = self._git("rev-parse", "HEAD").stdout.strip()
        return Commit(sha, message, time.strftime("%Y-%m-%d %H:%M:%S"))

    def _snapshot(self, path: Path, data: bytes) -> Path:
        self._ensure_root()
        rel = _mirror_rel(path)
        folder = self.snapshots / rel
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"{_stamp()}.bak"
        n = 1
        while dest.exists():
            dest = folder / f"{_stamp()}-{n}.bak"
            n += 1
        write_bytes_atomic(dest, data)
        return dest

    def history(self, path: str | Path) -> list[Commit]:
        """Newest first."""
        target = Path(path)
        if not self.git_enabled:
            folder = self.snapshots / _mirror_rel(target)
            if not folder.is_dir():
                return []
            files = sorted(folder.iterdir(), reverse=True)
            return [Commit(f.name, "snapshot", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(f.stat().st_mtime))) for f in files]

        if not (self.repo / ".git").is_dir():
            return []
        rel = _mirror_rel(target)
        proc = self._git(
            "log",
            "--format=%H%x1f%ad%x1f%s",
            "--date=iso",
            "--",
            rel,
            check=False,
        )
        if proc.returncode != 0:
            return []
        out: list[Commit] = []
        for line in proc.stdout.splitlines():
            if not line.strip():
                continue
            sha, when, summary = line.split("\x1f", 2)
            out.append(Commit(sha, summary, when))
        return out

    def content_at(self, path: str | Path, rev: str) -> bytes:
        if not self.git_enabled:
            raise BackupError("git is disabled")
        rel = _mirror_rel(Path(path))
        cmd = [
            self.git_bin or "git",
            "-c",
            "user.name=i3paw",
            "-c",
            "user.email=i3paw@localhost",
            "show",
            f"{rev}:{rel}",
        ]
        proc = subprocess.run(cmd, cwd=str(self.repo), capture_output=True)
        if proc.returncode != 0:
            raise BackupError(
                f"{rev} has no version of {path}: {proc.stderr.decode('utf-8', 'replace').strip()}"
            )
        return proc.stdout

    def restore(self, path: str | Path, rev: str, *, message: str | None = None) -> bytes:
        """Write the version at ``rev`` back to the file and record it."""
        target = Path(path)
        data = self.content_at(target, rev)
        write_bytes_atomic(target, data)
        self.record(target, message or f"restore: {target.name} to {rev[:7]}")
        return data

    def undo_last(self, path: str | Path) -> Commit:
        """Return the file to its previous recorded state.

        The restore is recorded as a new commit, so history only ever grows and
        the undo itself can be undone.
        """
        target = Path(path)
        commits = self.history(target)
        if len(commits) < 2:
            raise UndoUnavailable(
                f"only {len(commits)} recorded version(s) of {target.name}; nothing to undo"
            )
        previous = commits[1]
        if not self.git_enabled:
            data = (self.snapshots / _mirror_rel(target) / previous.sha).read_bytes()
            write_bytes_atomic(target, data)
            self._snapshot(target, data)
            return previous
        data = self.content_at(target, previous.sha)
        write_bytes_atomic(target, data)
        commit = self.record(target, f"undo: {target.name} back to {previous.short}")
        return commit or previous
