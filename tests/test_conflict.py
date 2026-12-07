"""The hand-edit conflict check.

If the file on disk is not the file the app read, the write is refused. Nothing
is merged, nothing is guessed, nothing is silently overwritten.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from i3paw.config.apply import apply_change
from i3paw.config.backup import Guard
from i3paw.config.state import ConflictError, assert_unchanged, capture


@pytest.fixture
def config(tmp_path: Path) -> Path:
    path = tmp_path / "home" / ".config" / "i3" / "config"
    path.parent.mkdir(parents=True)
    path.write_text("gaps inner 10\n", encoding="utf-8")
    return path


def test_capture_changes_when_content_changes(config: Path) -> None:
    before = capture(config)
    config.write_text("gaps inner 11\n", encoding="utf-8")
    after = capture(config)
    assert before is not None and after is not None
    assert before.sha256 != after.sha256


def test_same_content_same_fingerprint(config: Path) -> None:
    assert capture(config) == capture(config)


def test_missing_file_captures_as_none(tmp_path: Path) -> None:
    assert capture(tmp_path / "nope") is None


def test_assert_unchanged_raises_on_edit(config: Path) -> None:
    before = capture(config)
    config.write_text("gaps inner 11\n", encoding="utf-8")
    with pytest.raises(ConflictError) as excinfo:
        assert_unchanged(config, before)
    assert "changed by something else" in str(excinfo.value)


def test_assert_unchanged_raises_on_delete(config: Path) -> None:
    before = capture(config)
    config.unlink()
    with pytest.raises(ConflictError) as excinfo:
        assert_unchanged(config, before)
    assert "deleted" in str(excinfo.value)


def test_apply_refuses_a_hand_edited_file(config: Path, tmp_path: Path) -> None:
    guard = Guard(data_root=tmp_path / "data")
    read_state = capture(config)
    config.write_text("gaps inner 99  # edited in vim\n", encoding="utf-8")

    result = apply_change(config, "gaps inner 4\n", guard=guard, expected=read_state)

    assert result.ok is False
    assert result.stage == "check"
    assert config.read_text(encoding="utf-8") == "gaps inner 99  # edited in vim\n"
    assert not guard.bak_path(config).exists()


def test_apply_proceeds_when_the_file_is_untouched(config: Path, tmp_path: Path) -> None:
    guard = Guard(data_root=tmp_path / "data")
    read_state = capture(config)
    result = apply_change(config, "gaps inner 4\n", guard=guard, expected=read_state)
    assert result.ok is True
    assert config.read_text(encoding="utf-8") == "gaps inner 4\n"
