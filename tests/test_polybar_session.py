"""The polybar bar section: reading through inherit, planning, and the check.

polybar has no config validator, so these tests pin what the check does claim
(keys, colours, fonts, module names, a restart that leaves a bar running) and
what it does not (anything about how the bar will look or whether a module's
own options are meaningful).
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.schema import polybar as schema
from i3paw.tools.polybar import PolybarSession

from conftest import FIXTURES


def make(tmp_path: Path, running: bool = True, after: bool | None = None) -> PolybarSession:
    folder = tmp_path / "polybar"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "polybar" / "config.ini", folder / "config.ini")
    discovery = Discovery(
        tool="polybar", primary=folder / "config.ini", exists=True, files=[folder / "config.ini"]
    )
    state = {"now": running}

    def look() -> bool:
        return state["now"]

    def restart() -> None:
        if after is not None:
            state["now"] = after

    session = PolybarSession(
        discovery,
        Guard(data_root=tmp_path / "data", git=True),
        restart=restart,
        running=look,
    )
    return session


def test_the_bar_keys_are_grouped_and_documented():
    assert [group.name for group in schema.GROUPS] == [
        "Geometry",
        "Colours",
        "Corners",
        "Fonts",
        "Modules",
        "Separators",
        "Tray",
        "Click and scroll",
        "Struts, stacking and IPC",
    ]
    keys = schema.keys()
    assert len(keys) == len(set(keys))
    assert len(keys) == 81
    for setting in schema.ALL:
        assert setting.block == ("bar",)


def test_the_fixtures_bars_and_modules_are_found(tmp_path):
    session = make(tmp_path)
    assert session.bars() == ["bar/main", "bar/second"]
    assert session.modules() == ["cpu", "date", "memory"]


def test_a_value_is_read_through_inherit(tmp_path):
    session = make(tmp_path)
    assert session.value(schema.BY_KEY["width"], "bar/second") == "100%"
    assert session.value(schema.BY_KEY["monitor"], "bar/second") == "HDMI-1"
    assert session.value(schema.BY_KEY["bottom"], "bar/second") == "true"
    assert session.value(schema.BY_KEY["bottom"], "bar/main") is None


def test_one_key_change_touches_one_line(tmp_path):
    session = make(tmp_path)
    edit = session.plan_options({"height": "30"}, "bar/main")
    before = edit.before.splitlines()
    after = edit.after.splitlines()
    changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
    assert len(changed) == 1
    assert after[changed[0]] == "height = 30"


def test_a_new_key_lands_inside_the_bar_it_belongs_to(tmp_path):
    session = make(tmp_path)
    edit = session.plan_options({"radius": "8"}, "bar/main")
    lines = edit.after.splitlines()
    assert "radius = 8" in lines
    assert lines.index("radius = 8") < lines.index("[bar/second]")
    assert lines.index("radius = 8") > lines.index("[bar/main]")


def test_a_value_polybar_could_not_read_is_refused(tmp_path):
    session = make(tmp_path)
    with pytest.raises(ValueError):
        session.plan_options({"tray-position": "middle"}, "bar/main")
    with pytest.raises(KeyError):
        session.plan_options({"frobnicate": "1"}, "bar/main")


def test_the_check_says_what_it_is_and_names_a_missing_module(tmp_path):
    session = make(tmp_path)
    edit = session.plan_options({"height": "30"}, "bar/main")
    verdict = session.validate_edit(edit)
    assert verdict.ok
    assert "no config validator" in verdict.message
    assert any("pulseaudio" in warning for warning in verdict.warnings)
    assert not any("enable-ipc" in warning for warning in verdict.warnings)


def test_a_bad_colour_or_font_is_refused(tmp_path):
    session = make(tmp_path)
    edit = session.plan_options({"height": "30"}, "bar/main")
    broken = edit.after.replace("font-0 = JetBrainsMono Nerd Font:size=10;2", "font-0 = ;2")
    from i3paw.tools.i3 import Edit

    verdict = session.validate_edit(Edit(edit.path, edit.before, broken, "font", edit.state))
    assert not verdict.ok
    assert "font" in verdict.message


def test_a_restart_that_leaves_no_bar_puts_the_file_back(tmp_path):
    session = make(tmp_path, running=True, after=False)
    before = session.primary.read_text()
    edit = session.plan_options({"height": "30"}, "bar/main")
    result = session.apply([edit])
    assert not result.ok
    assert session.primary.read_text() == before
    assert "not running" in result.reason


def test_a_bar_that_was_not_running_is_not_restarted_into_a_rollback(tmp_path):
    session = make(tmp_path, running=False, after=False)
    edit = session.plan_options({"height": "30"}, "bar/main")
    result = session.apply([edit])
    assert result.ok, "nothing was running to lose, so there is nothing to roll back"


def test_a_restart_that_leaves_a_bar_keeps_the_change(tmp_path):
    session = make(tmp_path, running=True, after=True)
    edit = session.plan_options({"height": "30"}, "bar/main")
    result = session.apply([edit])
    assert result.ok
    assert "height = 30" in session.primary.read_text()
    assert (session.primary.parent / "config.ini.bak").is_file()


def test_a_font_is_split_and_put_back_together_without_losing_anything():
    family, rest, offset = schema.font_parts("Font Awesome 6 Free:style=Solid:size=10;3")
    assert (family, rest, offset) == ("Font Awesome 6 Free", "style=Solid:size=10", "3")
    assert schema.font_size(rest) == "10"
    assert schema.font_set_size(rest, "12") == "style=Solid:size=12"
    assert schema.font_set_size(rest, "") == "style=Solid"
    assert schema.font_value(family, rest, offset) == "Font Awesome 6 Free:style=Solid:size=10;3"
    assert schema.font_value("Iosevka", "", "0") == "Iosevka"
    assert schema.font_value("", "style=Solid", "2") == "", "no family, no invented name"


def test_a_module_option_is_read_and_written_in_its_own_section(tmp_path):
    session = make(tmp_path)
    assert session.module_type("cpu") == "internal/cpu"
    assert session.module_values("cpu")["warn-percentage"] == "90"
    edit = session.plan_module_options("cpu", {"warn-percentage": "75"})
    lines = edit.after.splitlines()
    changed = [i for i, (a, b) in enumerate(zip(edit.before.splitlines(), lines)) if a != b]
    assert len(changed) == 1
    assert lines[changed[0]] == "warn-percentage = 75"
    assert lines.index("warn-percentage = 75") > lines.index("[module/cpu]")
    assert lines.index("warn-percentage = 75") < lines.index("[module/date]")


def test_an_option_the_module_does_not_read_is_refused(tmp_path):
    session = make(tmp_path)
    with pytest.raises(KeyError):
        session.plan_module_options("cpu", {"format-connected": "<label>"})
    with pytest.raises(ValueError):
        session.plan_module_options("cpu", {"warn-percentage": "hot"})


def test_a_new_module_is_a_section_with_only_its_type(tmp_path):
    session = make(tmp_path)
    edit = session.plan_add_module("battery", "internal/battery")
    assert "[module/battery]\ntype = internal/battery" in edit.after
    with pytest.raises(ValueError):
        session.plan_add_module("cpu", "internal/cpu")
    with pytest.raises(ValueError):
        session.plan_add_module("thing", "internal/nonsense")


def test_a_module_a_bar_still_names_is_not_removed(tmp_path):
    session = make(tmp_path)
    with pytest.raises(ValueError) as caught:
        session.plan_remove_module("cpu")
    assert "modules-right" in str(caught.value)


def test_an_unused_module_is_removed_whole(tmp_path):
    session = make(tmp_path)
    session.primary.write_text(
        session.primary.read_text().replace(
            "modules-right = pulseaudio cpu memory battery", "modules-right = pulseaudio cpu battery"
        )
    )
    session.load()
    edit = session.plan_remove_module("memory")
    assert "[module/memory]" in edit.before
    assert "[module/memory]" not in edit.after
    assert "RAM %percentage_used%%" not in edit.after


def test_the_check_names_an_option_this_module_does_not_read(tmp_path):
    session = make(tmp_path)
    session.primary.write_text(
        session.primary.read_text().replace(
            "[module/cpu]\ntype = internal/cpu", "[module/cpu]\ntype = internal/cpu\nlabel-nonsense = oops"
        )
    )
    session.load()
    edit = session.plan_options({"height": "30"}, "bar/main")
    verdict = session.validate_edit(edit)
    assert verdict.ok
    assert any("label-nonsense" in warning and "internal/cpu" in warning for warning in verdict.warnings)


def test_a_strftime_key_is_never_treated_as_a_format_string():
    """The date module's date and time are strftime, so %H is an hour, not a tag.

    A format editor that offers the tag palette on these turns the clock into
    the literal text "%H", which breaks the bar without breaking polybar.
    """
    from i3paw.schema import modules as module_schema

    date = module_schema.BY_NAME["date"]
    for key in ("date", "date-alt", "time", "time-alt"):
        assert module_schema.is_strftime(date, key), key
        assert not module_schema.is_format_key(date, key), key
    assert module_schema.is_format_key(date, "format")
    assert "time" not in module_schema.format_keys(date)
    assert "format" in module_schema.format_keys(date)
    assert module_schema.is_strftime(module_schema.BY_NAME["battery"], "time-format")


def test_tags_are_read_from_the_string_and_unknown_ones_are_only_marked():
    from i3paw.schema import modules as module_schema

    cpu = module_schema.BY_NAME["cpu"]
    text = "<label> <ramp-coreload> <nonsense>"
    assert module_schema.format_tags(text) == ("label", "ramp-coreload", "nonsense")
    assert module_schema.format_tags("%H:%M %{F#fff}text") == ()
    marked = module_schema.unknown_tags(cpu, text, ("label", "ramp-coreload"))
    assert marked == ("nonsense",), "a tag the module does not document is marked, not refused"


def test_each_module_offers_the_tags_its_documentation_lists():
    from i3paw.schema import modules as module_schema

    cpu = module_schema.BY_NAME["cpu"]
    assert "ramp-coreload" in module_schema.documented_tags(cpu)
    assert module_schema.unknown_tags(cpu, "<label> <nonsense>", module_schema.documented_tags(cpu)) == (
        "nonsense",
    )
    assert module_schema.documented_tags(module_schema.BY_NAME["date"]) == ("label",)
