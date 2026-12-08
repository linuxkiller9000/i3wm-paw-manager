"""The dunst session: the base file, the drop-ins, and which one decides a value.

dunst reads dunstrc and then every file in dunstrc.d in alphabetical order, and
the last file that sets a key wins. The tests here are about that: a change goes
to the file that decides the value today, a key set in a drop-in is not silently
shadowed by writing the base file instead, and a key in the wrong section is
named as such rather than as a typo.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.schema import dunst as schema
from i3paw.tools.dunst import DunstSession

from conftest import FIXTURES


def dunst_session(tmp_path: Path, *, running=None) -> DunstSession:
    folder = tmp_path / "dunst"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "dunst" / "dunstrc", folder / "dunstrc")
    drop = folder / "dunstrc.d"
    drop.mkdir(exist_ok=True)
    for name in ("10-font", "50-timeout"):
        shutil.copy(FIXTURES / "dunst" / "dunstrc.d" / name, drop / name)
    files = [folder / "dunstrc", drop / "10-font", drop / "50-timeout"]
    discovery = Discovery(tool="dunst", primary=folder / "dunstrc", exists=True, files=files)
    return DunstSession(
        discovery,
        Guard(data_root=tmp_path / "data", git=True),
        reload=lambda: None,
        running=running or (lambda: True),
    )


def test_a_drop_in_wins_over_the_base_file(tmp_path):
    session = dunst_session(tmp_path)
    assert session.raw("global", "font") == "Iosevka 11"
    assert session.owner("global", "font").name == "10-font"


def test_a_key_only_the_base_file_sets_comes_from_there(tmp_path):
    session = dunst_session(tmp_path)
    assert session.raw("global", "width") == "300"
    assert session.owner("global", "width").name == "dunstrc"


def test_the_urgency_sections_are_the_ones_the_file_has(tmp_path):
    session = dunst_session(tmp_path)
    assert session.urgency_sections() == ["urgency_low", "urgency_normal", "urgency_critical"]


def test_a_change_is_written_to_the_file_that_decides_the_value(tmp_path):
    session = dunst_session(tmp_path)
    edits = session.plan_changes([("global", "font", "Mono 10")])
    assert len(edits) == 1
    assert edits[0].path.name == "10-font"
    assert "Mono 10" in edits[0].after
    # the base file's own font line is not the one that decides the value, and
    # it is not rewritten either
    base = (tmp_path / "dunst" / "dunstrc").read_text()
    assert "JetBrainsMono Nerd Font 10" in base
    assert "Mono 10" not in base


def test_a_key_no_file_sets_is_written_to_the_base_file(tmp_path):
    session = dunst_session(tmp_path)
    edits = session.plan_changes([("global", "gap_size", "5")])
    assert edits[0].path.name == "dunstrc"
    assert "gap_size = 5" in edits[0].after


def test_a_change_in_an_urgency_section_stays_in_its_section(tmp_path):
    session = dunst_session(tmp_path)
    edits = session.plan_changes([("urgency_normal", "timeout", "20")])
    assert edits[0].path.name == "50-timeout"
    after = edits[0].after
    assert "timeout = 20" in after
    # the global width is not touched by an urgency edit
    assert "width = 300" in (tmp_path / "dunst" / "dunstrc").read_text()


def test_two_sections_in_two_files_become_two_edits(tmp_path):
    session = dunst_session(tmp_path)
    edits = session.plan_changes(
        [("global", "font", "Mono 10"), ("urgency_normal", "timeout", "20")]
    )
    assert {edit.path.name for edit in edits} == {"10-font", "50-timeout"}


def test_a_key_the_current_dunst_does_not_read_is_named_with_its_replacement(tmp_path):
    session = dunst_session(tmp_path)
    found = dict(session.unknown_keys("global"))
    assert "rule" in found["markup"]
    assert "rule" in found["alignment"]
    assert "rule" in found["icon_position"]


def test_a_key_in_the_wrong_section_says_which_section_reads_it(tmp_path):
    session = dunst_session(tmp_path)
    found = dict(session.unknown_keys("urgency_critical"))
    assert found["frame_width"] == "dunst reads it in [global], not here"


def test_a_value_that_is_not_a_time_is_refused_before_it_is_staged(tmp_path):
    session = dunst_session(tmp_path)
    with pytest.raises(ValueError, match="timeout: expected a whole number of seconds"):
        session.plan_changes([("urgency_normal", "timeout", "ten")])


def test_a_key_dunst_does_not_read_in_a_section_cannot_be_staged_there(tmp_path):
    session = dunst_session(tmp_path)
    with pytest.raises(KeyError, match="width is not a key dunst reads in"):
        session.plan_changes([("urgency_normal", "width", "300")])


def test_the_check_warns_about_a_removed_key_and_passes_the_edit(tmp_path):
    session = dunst_session(tmp_path)
    edit = session.plan_changes([("global", "gap_size", "5")])[0]
    verdict = session.validate_edit(edit)
    assert verdict.ok
    assert any("markup was removed" in warning for warning in verdict.warnings)


def test_the_check_refuses_a_key_that_is_outside_any_section(tmp_path):
    """dunst reads keys from sections only, so a stray line is a real failure."""
    session = dunst_session(tmp_path)
    edit = session.plan_changes([("global", "gap_size", "5")])[0]
    broken = edit.__class__(
        edit.path, edit.before, "gap_size = 5\n", edit.summary, edit.state
    )
    verdict = session.validate_edit(broken)
    assert not verdict.ok
    assert "outside any [section]" in verdict.message


def test_applying_writes_the_file_and_asks_dunst_to_reload(tmp_path):
    calls = []
    session = dunst_session(tmp_path)
    session.reload = lambda: calls.append("reload")
    edits = session.plan_changes([("global", "gap_size", "5")])
    result = session.apply(edits)
    assert result.ok
    assert calls == ["reload"]
    assert "gap_size = 5" in (tmp_path / "dunst" / "dunstrc").read_text()


def test_a_reload_that_leaves_no_dunst_puts_the_file_back(tmp_path):
    state = {"running": True}
    session = dunst_session(tmp_path, running=lambda: state["running"])
    before = (tmp_path / "dunst" / "dunstrc").read_text()

    def reload():
        state["running"] = False  # dunst exits on a config it cannot read

    session.reload = reload
    edits = session.plan_changes([("global", "gap_size", "5")])
    result = session.apply(edits)
    assert not result.ok
    assert "dunst is not running" in result.reason
    assert (tmp_path / "dunst" / "dunstrc").read_text() == before


def test_dunst_not_running_means_no_reload_and_no_rollback(tmp_path):
    calls = []
    session = dunst_session(tmp_path, running=lambda: False)
    session.reload = lambda: calls.append("reload")
    edits = session.plan_changes([("global", "gap_size", "5")])
    result = session.apply(edits)
    assert result.ok
    assert calls == []
    assert "gap_size = 5" in (tmp_path / "dunst" / "dunstrc").read_text()
