"""The apply pipeline: validate, back up, write, record, reload, verify, roll back."""

from __future__ import annotations

from pathlib import Path

import pytest

from i3paw.config.apply import apply_change
from i3paw.config.backup import Guard
from i3paw.config.state import capture


@pytest.fixture
def config(tmp_path: Path) -> Path:
    path = tmp_path / "home" / ".config" / "i3" / "config"
    path.parent.mkdir(parents=True)
    path.write_text("gaps inner 10\n", encoding="utf-8")
    return path


@pytest.fixture
def guard(tmp_path: Path) -> Guard:
    return Guard(data_root=tmp_path / "data")


def test_happy_path_writes_records_and_keeps_the_original(config: Path, guard: Guard) -> None:
    calls: list[str] = []
    result = apply_change(
        config,
        "gaps inner 4\n",
        guard=guard,
        expected=capture(config),
        validator=lambda data: calls.append("validate"),
        reload=lambda: calls.append("reload"),
        verify=lambda: calls.append("verify"),
        summary="i3: gaps.inner 10 -> 4",
    )
    assert result.ok is True
    assert [step.name for step in result.steps] == [
        "check",
        "read",
        "validate",
        "backup",
        "write",
        "record",
        "reload",
        "verify",
    ]
    assert calls == ["validate", "reload", "verify"]
    assert config.read_text(encoding="utf-8") == "gaps inner 4\n"
    assert guard.bak_path(config).read_text(encoding="utf-8") == "gaps inner 10\n"
    assert result.commit is not None
    assert result.commit.summary == "i3: gaps.inner 10 -> 4"


def test_a_failed_validation_writes_nothing(config: Path, guard: Guard) -> None:
    def validator(data: bytes) -> None:
        raise ValueError("unknown directive")

    result = apply_change(
        config, "bogus\n", guard=guard, expected=capture(config), validator=validator
    )
    assert result.ok is False
    assert result.stage == "validate"
    assert config.read_text(encoding="utf-8") == "gaps inner 10\n"
    assert not guard.bak_path(config).exists()


def test_a_failed_reload_rolls_the_file_back(config: Path, guard: Guard) -> None:
    def reload() -> None:
        raise RuntimeError("i3 refused to reload")

    result = apply_change(
        config, "gaps inner 4\n", guard=guard, expected=capture(config), reload=reload
    )
    assert result.ok is False
    assert result.stage == "reload"
    assert config.read_text(encoding="utf-8") == "gaps inner 10\n"
    assert "previous config restored" in result.reason


def test_a_failed_verify_rolls_the_file_back(config: Path, guard: Guard) -> None:
    def verify() -> None:
        raise RuntimeError("i3 is not answering")

    result = apply_change(
        config, "gaps inner 4\n", guard=guard, expected=capture(config), verify=verify
    )
    assert result.ok is False
    assert result.stage == "verify"
    assert config.read_text(encoding="utf-8") == "gaps inner 10\n"


def test_the_rollback_is_recorded_in_history(config: Path, guard: Guard) -> None:
    def reload() -> None:
        raise RuntimeError("nope")

    apply_change(config, "gaps inner 4\n", guard=guard, expected=capture(config), reload=reload)
    history = guard.history(config)
    assert history, "the change should have been recorded"
    assert history[0].summary.startswith("rollback:")


def test_a_missing_file_is_refused(config: Path, guard: Guard) -> None:
    config.unlink()
    result = apply_change(config, "gaps inner 4\n", guard=guard, expected=None)
    assert result.ok is False
    assert result.stage in ("check", "read")
