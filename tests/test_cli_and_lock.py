"""The doctor command is read-only, and the lock keeps one writer."""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import write_config
from i3paw.cli import doctor, main
from i3paw.config.backup import Guard
from i3paw.lock import AlreadyRunning, InstanceLock


def test_doctor_reports_every_tool(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    write_config(home, "i3")
    report = doctor(env={"HOME": str(home)}, home=str(home))
    assert set(report["configs"]) == {"i3", "picom", "polybar", "dunst"}
    assert report["configs"]["i3"]["exists"] is True
    assert report["configs"]["dunst"]["exists"] is False
    assert report["configs"]["i3"]["bak"] is None
    assert report["configs"]["i3"]["history"] == 0


def test_doctor_creates_nothing(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    write_config(home, "i3")
    before = sorted(p for p in home.rglob("*"))
    doctor(env={"HOME": str(home)}, home=str(home))
    after = sorted(p for p in home.rglob("*"))
    assert before == after
    assert not (tmp_path / "home/.local").exists()


def test_doctor_json_output(tmp_path: Path, capsys) -> None:
    home = tmp_path / "home"
    home.mkdir()
    write_config(home, "polybar")
    code = main(["--json"])
    assert code == 0
    out = capsys.readouterr().out
    assert '"configs"' in out


def test_guard_construction_alone_creates_nothing(tmp_path: Path) -> None:
    data = tmp_path / "data"
    Guard(data_root=data)
    assert not data.exists()


def test_lock_allows_one_holder(tmp_path: Path) -> None:
    path = tmp_path / "lock"
    first = InstanceLock(path)
    assert first.acquire() is True
    second = InstanceLock(path)
    assert second.acquire() is False
    with pytest.raises(AlreadyRunning):
        with InstanceLock(path):
            pass
    first.release()
    third = InstanceLock(path)
    assert third.acquire() is True
    third.release()


def test_lock_releases_on_exit(tmp_path: Path) -> None:
    path = tmp_path / "lock"
    with InstanceLock(path):
        pass
    with InstanceLock(path):
        pass
