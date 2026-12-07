"""The backup rules: one .bak, written once, never overwritten.

The original code overwrote ``config.bak`` on every press, so pressing the
button twice destroyed the only copy of what the user had before the app
touched anything. ``test_second_press_never_overwrites_the_original`` is the
regression test for that: it fails the moment anyone reintroduces the copy.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from i3paw.config.backup import BackupError, Guard, UndoUnavailable

GIT = shutil.which("git") is not None
needs_git = pytest.mark.skipif(not GIT, reason="git not installed")


@pytest.fixture
def guard(tmp_path: Path) -> Guard:
    return Guard(data_root=tmp_path / "data")


@pytest.fixture
def config(tmp_path: Path) -> Path:
    path = tmp_path / "home" / ".config" / "i3" / "config"
    path.parent.mkdir(parents=True)
    path.write_text("gaps inner 10\n", encoding="utf-8")
    return path


def test_first_backup_created_from_the_original(guard: Guard, config: Path) -> None:
    result = guard.ensure_bak(config)
    assert result.created is True
    assert result.reason == "created"
    assert result.path.read_bytes() == config.read_bytes()


def test_second_press_never_overwrites_the_original(guard: Guard, config: Path) -> None:
    """The defect that must stay dead."""
    first = guard.ensure_bak(config)
    original = first.path.read_bytes()
    original_mtime = first.path.stat().st_mtime_ns

    # The user changes the file, and the app backs up again. Twice.
    config.write_text("gaps inner 4\n", encoding="utf-8")
    second = guard.ensure_bak(config)
    third = guard.ensure_bak(config)

    assert second.created is False and third.created is False
    assert second.reason == "already present"
    assert first.path.read_bytes() == original
    assert first.path.stat().st_mtime_ns == original_mtime
    assert b"inner 10" in first.path.read_bytes()
    assert b"inner 4" not in first.path.read_bytes()


def test_backup_of_a_missing_file_is_a_no_op(guard: Guard, tmp_path: Path) -> None:
    missing = tmp_path / "nope" / "config"
    result = guard.ensure_bak(missing)
    assert result.created is False
    assert result.reason == "source missing"
    assert not result.path.exists()


def test_backup_keeps_the_file_mode(guard: Guard, config: Path) -> None:
    os.chmod(config, 0o600)
    result = guard.ensure_bak(config)
    assert (result.path.stat().st_mode & 0o777) == 0o600


def test_restore_from_bak_records_the_restore(guard: Guard, config: Path) -> None:
    guard.ensure_bak(config)
    config.write_text("gaps inner 0\n", encoding="utf-8")
    guard.restore_bak(config)
    assert config.read_text(encoding="utf-8") == "gaps inner 10\n"


def test_restore_without_a_bak_is_an_error(guard: Guard, config: Path) -> None:
    with pytest.raises(BackupError):
        guard.restore_bak(config)


@needs_git
def test_each_record_is_a_commit(guard: Guard, config: Path) -> None:
    guard.record(config, "i3: gaps.inner 10 -> 8")
    config.write_text("gaps inner 8\n", encoding="utf-8")
    guard.record(config, "i3: gaps.inner 8 -> 6")
    history = guard.history(config)
    assert len(history) == 2
    assert history[0].summary == "i3: gaps.inner 8 -> 6"
    assert history[1].summary == "i3: gaps.inner 10 -> 8"


@needs_git
def test_recording_an_unchanged_file_makes_no_commit(guard: Guard, config: Path) -> None:
    assert guard.record(config, "first") is not None
    assert guard.record(config, "again") is None
    assert len(guard.history(config)) == 1


@needs_git
def test_undo_restores_the_previous_bytes_and_records_itself(guard: Guard, config: Path) -> None:
    guard.record(config, "baseline")
    config.write_text("gaps inner 2\n", encoding="utf-8")
    guard.record(config, "i3: gaps.inner 10 -> 2")

    guard.undo_last(config)

    assert config.read_text(encoding="utf-8") == "gaps inner 10\n"
    history = guard.history(config)
    assert history[0].summary.startswith("undo:")


@needs_git
def test_undo_with_only_a_baseline_is_refused(guard: Guard, config: Path) -> None:
    guard.record(config, "baseline")
    with pytest.raises(UndoUnavailable):
        guard.undo_last(config)


@needs_git
def test_restore_an_older_revision(guard: Guard, config: Path) -> None:
    guard.record(config, "baseline")
    config.write_text("gaps inner 7\n", encoding="utf-8")
    guard.record(config, "second")
    oldest = guard.history(config)[-1].sha
    guard.restore(config, oldest)
    assert config.read_text(encoding="utf-8") == "gaps inner 10\n"


@needs_git
def test_the_repo_tracks_only_the_config_it_was_given(guard: Guard, config: Path) -> None:
    guard.record(config, "baseline")
    stray = config.parent.parent / "something-else"
    stray.write_text("not a config\n", encoding="utf-8")
    guard.record(config, "second")
    tracked = guard._git("ls-files").stdout.split()
    assert tracked == ["files" + str(config).replace(os.sep, "/")]
    assert all("something-else" not in name for name in tracked)


def test_snapshots_when_git_is_switched_off(tmp_path: Path, config: Path) -> None:
    guard = Guard(data_root=tmp_path / "data", git=False)
    assert guard.git_enabled is False
    guard.record(config, "baseline")
    config.write_text("gaps inner 3\n", encoding="utf-8")
    guard.record(config, "change")
    history = guard.history(config)
    assert len(history) == 2
    guard.undo_last(config)
    assert config.read_text(encoding="utf-8") == "gaps inner 10\n"


def test_missing_git_falls_back_to_snapshots(tmp_path: Path, config: Path, monkeypatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    guard = Guard(data_root=tmp_path / "data")
    assert guard.git_enabled is False
    assert any("git not found" in note for note in guard.notes)
    guard.record(config, "baseline")
    assert guard.history(config)
