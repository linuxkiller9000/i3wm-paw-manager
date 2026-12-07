"""Bindings, modes and the 25 command builders, gated by i3 -C.

The binding editor is the part of the app that writes lines a person will
press, so every plan here is checked by i3's parser before it is trusted.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.parsers import bindings
from i3paw.schema import commands
from i3paw.tools.i3 import I3Session

from conftest import FIXTURES

I3_BIN = os.environ.get("I3PAW_I3_BIN") or shutil.which("i3")


def session_for(tmp_path: Path) -> I3Session:
    folder = tmp_path / "i3"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "i3" / "config", folder / "config")
    shutil.copy(FIXTURES / "i3" / "extra.conf", folder / "extra.conf")
    discovery = Discovery(
        tool="i3", primary=folder / "config", exists=True,
        files=[folder / "config", folder / "extra.conf"],
    )
    return I3Session(discovery, Guard(data_root=tmp_path / "data", git=True))


def require_i3(session: I3Session) -> None:
    if not session.i3_bin:
        pytest.skip("i3 is not installed")


def values_for(form) -> dict:
    values = {}
    for arg in form.args:
        if arg.kind == commands.ENUM:
            values[arg.key] = arg.values[0]
        elif arg.kind == commands.NUMBER:
            values[arg.key] = arg.default or "10"
        else:
            values[arg.key] = arg.default or "x"
    return values


# -- parsing --------------------------------------------------------------

def test_a_plain_binding():
    parsed = bindings.parse_line("bindsym", "Mod4+Return exec alacritty")
    assert parsed.understood
    assert parsed.modifiers == ("Mod4",)
    assert parsed.keysym == "Return"
    assert parsed.command == "exec alacritty"


def test_flags_before_and_after_the_key():
    before = bindings.parse_line("bindsym", "--release Mod4+x kill")
    after = bindings.parse_line("bindsym", "Mod4+x --release kill")
    assert before.flags == ("--release",) and before.key == "Mod4+x"
    assert after.flags == ("--release",) and after.key == "Mod4+x"
    assert before.command == after.command == "kill"


def test_a_mouse_button_binding():
    parsed = bindings.parse_line("bindsym", "--whole-window button3 kill")
    assert parsed.understood
    assert parsed.keysym == "button3"
    assert parsed.flags == ("--whole-window",)


def test_a_command_that_contains_spaces_and_quotes_is_kept_whole():
    parsed = bindings.parse_line("bindsym", """Mod4+shift+x exec sh -c 'echo "#"'""")
    assert parsed.command == """exec sh -c 'echo "#"'"""


def test_a_line_that_cannot_be_split_is_not_understood():
    assert not bindings.parse_line("bindsym", "justoneword").understood
    assert not bindings.parse_line("bindsym", "").understood


def test_a_key_that_is_not_modifiers_plus_one_key_is_not_understood():
    assert not bindings.parse_line("bindsym", "NotAModifier+x kill").understood


def test_rendering_a_binding_puts_flags_first():
    parsed = bindings.parse_line("bindsym", "Mod4+x --release kill")
    assert parsed.line() == "bindsym --release Mod4+x kill"


# -- reading the fixture --------------------------------------------------

def test_every_binding_is_found_including_inside_modes(tmp_path):
    session = session_for(tmp_path)
    rows = session.binding_rows()
    keys = {row.binding.key for row in rows}
    assert "$mod+Return" in keys
    assert "$mod+Shift+x" in keys
    in_mode = [row for row in rows if row.mode == "resize"]
    assert len(in_mode) == 3
    assert all(row.path.name == "config" for row in in_mode)


def test_modes_are_listed_once(tmp_path):
    session = session_for(tmp_path)
    assert session.modes() == ["resize"]


# -- planning -------------------------------------------------------------

def test_replacing_a_binding_keeps_indentation_and_neighbours(tmp_path):
    session = session_for(tmp_path)
    row = next(r for r in session.binding_rows() if r.binding.key == "$mod+Return")
    new = row.binding.with_values(key="$mod+Shift+Return", command="exec kitty", flags=())
    edit = session.plan_binding(row, new)
    assert edit is not None
    assert "bindsym $mod+Shift+Return exec kitty" in edit.after
    assert "bindsym $mod+Return exec $term" not in edit.after
    assert "bindcode 214 exec --no-startup-id xfce4-popup-whiskermenu" in edit.after


def test_replacing_a_binding_inside_a_mode_keeps_its_indent(tmp_path):
    session = session_for(tmp_path)
    row = next(r for r in session.binding_rows() if r.binding.key == "Left")
    edit = session.plan_binding(row, row.binding.with_values(
        key="Left", command="resize shrink width 20 px", flags=()))
    line = next(l for l in edit.after.splitlines() if "resize shrink width 20 px" in l)
    assert line.startswith("    bindsym")


def test_deleting_a_binding_removes_only_that_line(tmp_path):
    session = session_for(tmp_path)
    row = next(r for r in session.binding_rows() if r.binding.key == "$mod+Shift+x")
    edit = session.plan_binding_delete(row)
    assert "$mod+Shift+x" not in edit.after
    assert "$mod+Return" in edit.after
    assert len(edit.after.splitlines()) == len(edit.before.splitlines()) - 1


def test_adding_a_binding_lands_at_the_top_level(tmp_path):
    session = session_for(tmp_path)
    binding = bindings.parse_line("bindsym", "Mod4+t exec alacritty")
    edit = session.plan_binding_add(binding)
    lines = edit.after.splitlines()
    assert "bindsym Mod4+t exec alacritty" in lines
    assert lines.index("bindsym Mod4+t exec alacritty") < next(
        i for i, line in enumerate(lines) if line.strip().startswith("bar")
    )


def test_adding_a_binding_inside_a_mode_lands_before_its_closing_brace(tmp_path):
    session = session_for(tmp_path)
    binding = bindings.parse_line("bindsym", "Up resize grow height 10 px")
    edit = session.plan_binding_add(binding, mode="resize")
    lines = edit.after.splitlines()
    added = lines.index("    bindsym Up resize grow height 10 px")
    opening = max(i for i, line in enumerate(lines) if line.startswith('mode "resize"'))
    closing = next(i for i, line in enumerate(lines) if i > opening and line.strip() == "}")
    assert opening < added < closing


def test_a_new_mode_is_created_with_an_empty_block(tmp_path):
    session = session_for(tmp_path)
    edit = session.plan_mode_add("system")
    assert 'mode "system" {' in edit.after
    assert edit.after.rstrip().endswith("}")


def test_a_duplicate_mode_is_refused(tmp_path):
    session = session_for(tmp_path)
    with pytest.raises(ValueError):
        session.plan_mode_add("resize")


# -- the i3 gate ----------------------------------------------------------

@pytest.mark.parametrize("case", ["replace", "delete", "add", "add-in-mode", "new-mode"])
def test_every_binding_edit_is_accepted_by_i3(tmp_path, case):
    session = session_for(tmp_path)
    require_i3(session)
    if case == "replace":
        row = next(r for r in session.binding_rows() if r.binding.key == "$mod+Return")
        edit = session.plan_binding(row, row.binding.with_values(
            key="$mod+Shift+Return", command="exec kitty", flags=()))
    elif case == "delete":
        row = next(r for r in session.binding_rows() if r.binding.key == "$mod+Shift+x")
        edit = session.plan_binding_delete(row)
    elif case == "add":
        edit = session.plan_binding_add(bindings.parse_line("bindsym", "Mod4+t exec alacritty"))
    elif case == "add-in-mode":
        edit = session.plan_binding_add(
            bindings.parse_line("bindsym", "Up resize grow height 10 px"), mode="resize")
    else:
        edit = session.plan_mode_add("system")
    verdict = session.validate_edit(edit)
    assert verdict.ok, verdict.message


def test_the_command_builder_has_twenty_five_commands():
    assert len(commands.COMMANDS) == 25
    assert len(set(commands.command_names())) == 25


def test_every_command_form_renders_and_validates():
    for command in commands.COMMANDS:
        assert command.forms, command.name
        for form in command.forms:
            values = values_for(form)
            assert commands.validate(form, values) is None, (command.name, form.label)
            rendered = form.render(values)
            assert rendered.strip(), (command.name, form.label)


def test_a_missing_required_argument_is_reported():
    form = commands.BY_NAME["move"].form("move to a workspace")
    assert commands.validate(form, {"workspace": ""}) is not None


def test_an_invalid_enum_is_reported():
    form = commands.BY_NAME["split"].form("split")
    assert commands.validate(form, {"direction": "sideways"}) is not None


def test_every_rendered_command_is_accepted_by_i3(tmp_path):
    session = session_for(tmp_path)
    require_i3(session)
    for command in commands.COMMANDS:
        for form in command.forms:
            line = form.render(values_for(form))
            binding = bindings.parse_line("bindsym", f"Mod4+F12 {line}")
            edit = session.plan_binding_add(binding)
            verdict = session.validate_edit(edit)
            assert verdict.ok, f"{command.name} / {form.label}: {line}: {verdict.message}"
