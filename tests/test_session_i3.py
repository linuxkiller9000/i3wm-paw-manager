"""The i3 session: reading, planning, and the i3 -C gate.

Every test works on a copy of tests/fixtures/i3. Nothing here reads or writes
the developer's own config; tests/conftest.py fails the run if a real file moves.

The tests that call i3 -C use I3PAW_I3_BIN when it is set, otherwise whatever
``i3`` is on PATH, and are skipped when there is none.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.schema import i3 as schema
from i3paw.schema.model import COLOR, STRING, Setting
from i3paw.tools.i3 import I3Session, setting_key as key_of

from conftest import FIXTURES
from test_schema_i3 import SAMPLES

I3 = I3Session


def make_session(tmp_path: Path, extra: str = "") -> I3Session:
    folder = tmp_path / "i3"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "i3" / "config", folder / "config")
    shutil.copy(FIXTURES / "i3" / "extra.conf", folder / "extra.conf")
    if extra:
        with open(folder / "extra.conf", "a", encoding="utf-8") as handle:
            handle.write(extra)
    discovery = Discovery(
        tool="i3",
        primary=folder / "config",
        exists=True,
        files=[folder / "config", folder / "extra.conf"],
    )
    return I3Session(discovery, Guard(data_root=tmp_path / "data", git=True))


def text_of(session: I3Session) -> str:
    return session.text(session.primary)


def test_the_effective_value_is_the_last_line(tmp_path):
    # The fixture has gaps inner twice on purpose; i3 lets the later one win.
    session = make_session(tmp_path)
    assert session.value(schema.by_name("gaps")[0]) == "12"


def test_editing_a_repeated_directive_changes_the_line_i3_uses(tmp_path):
    session = make_session(tmp_path)
    edit = session.plan({"gaps:inner": "20"})[0]
    assert "gaps inner 20" in edit.after
    assert "gaps inner 10" in edit.after, "the earlier line must be left alone"
    assert "gaps inner 12" not in edit.after
    assert "exec --no-startup-id gaps inner 99" in edit.after


def test_a_missing_directive_is_inserted_before_the_first_block(tmp_path):
    session = make_session(tmp_path)
    assert session.value(schema.by_name("smart_gaps")[0]) is None
    edit = session.plan({"smart_gaps": "on"})[0]
    lines = edit.after.splitlines()
    assert "smart_gaps on" in lines
    assert lines.index("smart_gaps on") < next(
        index for index, line in enumerate(lines) if line.strip().startswith("bar")
    )


FIVE = ("border", "background", "text", "indicator", "child_border")


def focused_colour() -> Setting:
    return Setting("client.focused", "Focused", "Colours", COLOR, colors=len(FIVE))


def test_a_colour_line_keeps_all_five_values(tmp_path):
    session = make_session(tmp_path)
    setting = focused_colour()
    value = "#11111b #1e1e2e #cdd6f4 #89b4fa #89b4fa"
    edit = session.plan_setting(setting, value, insert=False)
    assert edit is not None
    line = next(l for l in edit.after.splitlines() if l.strip().startswith("client.focused "))
    assert line.split() == ["client.focused", *value.split()]


def test_a_bar_colour_is_only_matched_inside_the_bar_block(tmp_path):
    session = make_session(tmp_path)
    setting = Setting(
        "focused_workspace", "Focused workspace", "Colours", STRING, block=("bar", "colors")
    )
    assert session.value(setting) == "#89b4fa #89b4fa #11111b"
    assert len(session.locations(setting)) == 1


def test_a_bar_colour_does_not_match_the_same_name_at_the_top_level(tmp_path):
    session = make_session(tmp_path, extra="focused_workspace #ffffff #ffffff #ffffff\n")
    setting = Setting(
        "focused_workspace", "Focused workspace", "Colours", COLOR, block=("bar", "colors"),
        colors=3,
    )
    found = session.locations(setting)
    assert len(found) == 1
    assert found[0][0].name == "config"


def test_a_bar_colour_missing_from_the_config_is_not_added_at_the_top_level(tmp_path):
    session = make_session(tmp_path)
    setting = Setting("binding_mode", "Binding mode", "Colours", STRING, block=("bar", "colors"))
    assert session.value(setting) is None
    assert session.plan_setting(setting, "#11111b #1e1e2e #cdd6f4", insert=False) is None


def test_rename_rewrites_the_definition_and_every_reference(tmp_path):
    session = make_session(tmp_path)
    edits = session.plan_rename("$term", "$terminal")
    combined = "\n".join(edit.after for edit in edits)
    assert "set $terminal alacritty" in combined
    assert "exec $terminal" in combined
    assert "set $term alacritty" not in combined
    assert "exec $term\n" not in combined


def test_rename_does_not_touch_a_longer_name_that_starts_the_same(tmp_path):
    session = make_session(tmp_path, extra="set $modx 5\nbindsym $modx exec true\n")
    edits = session.plan_rename("$mod", "$super")
    combined = "\n".join(edit.after for edit in edits)
    assert "set $super Mod4" in combined
    assert "bindsym $super+Return" in combined
    assert "set $modx 5" in combined
    assert "bindsym $modx exec true" in combined


def test_rename_reaches_into_the_included_file(tmp_path):
    session = make_session(tmp_path, extra="bindsym $mod+z exec $term\n")
    edits = session.plan_rename("$term", "$terminal")
    touched = {edit.path.name for edit in edits}
    assert touched == {"config", "extra.conf"}
    included = next(edit for edit in edits if edit.path.name == "extra.conf")
    assert "exec $terminal" in included.after


def test_plan_mixed_plans_everything_from_one_baseline(tmp_path):
    session = make_session(tmp_path)
    edits = session.plan_mixed(
        changes={"gaps:inner": "20", "smart_gaps": "on"},
        colours=[(focused_colour(), "#11111b #1e1e2e #cdd6f4 #89b4fa #89b4fa")],
        variables=[("$mod", "Mod1")],
        renames=[("$term", "$terminal")],
    )
    assert len(edits) == 1, "one file, one edit"
    after = edits[0].after
    assert "gaps inner 20" in after
    assert "smart_gaps on" in after
    colour_line = next(l for l in after.splitlines() if l.strip().startswith("client.focused "))
    assert colour_line.split() == [
        "client.focused", "#11111b", "#1e1e2e", "#cdd6f4", "#89b4fa", "#89b4fa",
    ]
    assert "set $mod Mod1" in after
    assert "exec $terminal" in after


def test_plan_mixed_rejects_a_value_the_schema_refuses(tmp_path):
    session = make_session(tmp_path)
    with pytest.raises(ValueError):
        session.plan_mixed(changes={"gaps:inner": "banana"})


def test_the_fixture_itself_is_valid_i3(tmp_path):
    i3 = os.environ.get("I3PAW_I3_BIN") or shutil.which("i3")
    if not i3:
        pytest.skip("i3 is not installed")
    proc = subprocess.run(
        [i3, "-C", "-c", str(FIXTURES / "i3" / "config")], capture_output=True, text=True
    )
    assert proc.returncode == 0, proc.stderr


def test_validation_rejects_a_candidate_i3_cannot_parse(tmp_path):
    session = make_session(tmp_path)
    if not session.i3_bin:
        pytest.skip("i3 is not installed")
    good = session.plan({"gaps:inner": "20"})[0]
    assert session.validate_edit(good).ok

    broken = session.plan({"gaps:inner": "20"})[0]
    broken = type(broken)(broken.path, broken.before, broken.after.replace("gaps inner 20", "gaps inner banana"),
                          broken.summary, broken.state)
    verdict = session.validate_edit(broken)
    assert not verdict.ok
    assert "Expected one of these tokens" in verdict.message


def alternate(setting, current: str | None) -> str:
    """A second acceptable value, for the settings the fixture already has set."""
    from i3paw.schema.model import BOOL, ENUM, INT

    if setting.kind == ENUM:
        return next(v for v in setting.values if v != current)
    if setting.kind == BOOL:
        return "no" if (current or "").lower() in ("yes", "true", "on", "1") else "yes"
    if setting.kind == INT:
        return str(int(current or 0) + 1)
    return SAMPLES[setting.name]


def test_every_editable_setting_produces_a_config_i3_accepts(tmp_path):
    """The gate: the candidate for each editable setting, checked by i3."""
    session = make_session(tmp_path)
    if not session.i3_bin:
        pytest.skip("i3 is not installed")
    checked = 0
    for setting in schema.editable():
        value = SAMPLES[setting.name]
        if session.value(setting) == value:
            value = alternate(setting, session.value(setting))
        edits = session.plan_mixed(changes={key_of(setting): value})
        assert edits, f"{setting.name} produced no edit"
        verdict = session.validate_edit(edits[0])
        assert verdict.ok, f"{setting.name} -> {value}: {verdict.message}"
        checked += 1
    assert checked == len(schema.editable())


def test_apply_writes_the_file_and_records_a_backup(tmp_path):
    session = make_session(tmp_path)
    edit = session.plan({"gaps:inner": "20"})[0]
    session.apply([edit], reload=False)
    assert "gaps inner 20" in (tmp_path / "i3" / "config").read_text()
    assert (tmp_path / "i3" / "config.bak").is_file()
    assert session.guard.history(session.primary)
