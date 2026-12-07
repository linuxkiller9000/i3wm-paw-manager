"""Atomic writes: mode kept, no temp files left, a failed replace changes nothing."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from i3paw.config import atomic


def test_creates_a_new_file(tmp_path: Path) -> None:
    target = tmp_path / "config"
    atomic.write_text_atomic(target, "hello\n")
    assert target.read_text(encoding="utf-8") == "hello\n"
    assert (target.stat().st_mode & 0o777) == 0o644


def test_preserves_the_mode(tmp_path: Path) -> None:
    target = tmp_path / "config"
    target.write_text("old\n", encoding="utf-8")
    os.chmod(target, 0o600)
    atomic.write_text_atomic(target, "new\n")
    assert target.read_text(encoding="utf-8") == "new\n"
    assert (target.stat().st_mode & 0o777) == 0o600


def test_a_failed_replace_leaves_the_original(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "config"
    target.write_text("original\n", encoding="utf-8")

    def boom(*args, **kwargs):
        raise OSError("disk gone")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        atomic.write_text_atomic(target, "replacement\n")
    assert target.read_text(encoding="utf-8") == "original\n"


def test_no_temporary_files_are_left_behind(tmp_path: Path) -> None:
    target = tmp_path / "config"
    target.write_text("original\n", encoding="utf-8")
    atomic.write_text_atomic(target, "new\n")
    assert [p.name for p in tmp_path.iterdir()] == ["config"]


def test_missing_directory_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        atomic.write_text_atomic(tmp_path / "nope" / "config", "x\n")


def test_binary_round_trip(tmp_path: Path) -> None:
    target = tmp_path / "config"
    payload = b"\x00\x01not utf-8 \xff\n"
    atomic.write_bytes_atomic(target, payload)
    assert target.read_bytes() == payload
