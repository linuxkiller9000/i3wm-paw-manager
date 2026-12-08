"""The polybar bar editor, driven offscreen against the fixture.

The fixture has two bars, the second of which inherits the first, so the tests
can tell an inherited value from a written one, and a module list that names a
module the file does not define.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.schema import polybar as schema
from i3paw.tools.i3 import I3Session
from i3paw.tools.polybar import PolybarSession
from i3paw.ui.polybar_bar_page import FontRow, ModuleList, PolybarBarPage
from i3paw.ui.shell import MainWindow

from conftest import FIXTURES


def i3_session(tmp_path: Path) -> I3Session:
    folder = tmp_path / "i3"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "i3" / "config", folder / "config")
    discovery = Discovery(tool="i3", primary=folder / "config", exists=True, files=[folder / "config"])
    return I3Session(discovery, Guard(data_root=tmp_path / "data", git=True))


def polybar_session(tmp_path: Path) -> PolybarSession:
    folder = tmp_path / "polybar"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "polybar" / "config.ini", folder / "config.ini")
    discovery = Discovery(
        tool="polybar", primary=folder / "config.ini", exists=True, files=[folder / "config.ini"]
    )
    return PolybarSession(
        discovery,
        Guard(data_root=tmp_path / "data", git=True),
        restart=lambda: None,
        running=lambda: True,
    )


@pytest.fixture
def page(qapp, tmp_path):
    return PolybarBarPage(polybar_session(tmp_path))


@pytest.fixture
def window(qapp, tmp_path):
    session = i3_session(tmp_path)
    polybar = polybar_session(tmp_path)
    win = MainWindow(session, session.guard, polybar=polybar)
    yield win
    win.close()
    win.deleteLater()


def test_the_page_lists_both_bars_and_every_key(page):
    assert [page.bar_combo.itemText(i) for i in range(page.bar_combo.count())] == [
        "bar/main",
        "bar/second",
    ]
    assert set(page.rows) == set(schema.keys())
    assert len(page.rows) == 81
    assert isinstance(page.rows["modules-left"], ModuleList)
    assert isinstance(page.rows["font-0"], FontRow)


def test_an_inherited_value_says_which_bar_it_came_from(page):
    page.bar = "bar/second"
    page.reload()
    width = page.rows["width"]
    assert not width.badge.isHidden()
    assert width.badge.text() == "from bar/main"
    monitor = page.rows["monitor"]
    assert monitor.badge.isHidden(), "monitor is written in bar/second itself"


def test_editing_one_key_stages_one_line_inside_the_selected_bar(page):
    height = page.rows["height"]
    height.control.setText("32")
    assert page.changes() == {"height": "32"}
    edits = page.plan()
    assert len(edits) == 1
    before = edits[0].before.splitlines()
    after = edits[0].after.splitlines()
    changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
    assert len(changed) == 1
    assert after[changed[0]] == "height = 32"
    assert changed[0] < after.index("[bar/second]")


def test_an_inherited_row_writes_an_override_into_the_child(page):
    page.bar = "bar/second"
    page.reload()
    page.rows["width"].control.setText("80%")
    edits = page.plan()
    lines = edits[0].after.splitlines()
    assert "width = 80%" in lines
    assert lines.index("width = 80%") > lines.index("[bar/second]"), (
        "the parent keeps its own width; the child gets an override"
    )
    assert lines[lines.index("[bar/main]") + 1] == "monitor ="


def test_a_module_can_be_added_moved_and_removed(page):
    left = page.rows["modules-left"]
    assert left.value() == "i3 xworkspaces"
    left.choices.setCurrentText("cpu")
    left.add()
    assert page.changes()["modules-left"] == "i3 xworkspaces cpu"
    left.assigned.setCurrentRow(2)
    left.move(-1)
    assert page.changes()["modules-left"] == "i3 xworkspaces cpu".replace(
        "xworkspaces cpu", "cpu xworkspaces"
    )
    left.remove()
    assert "modules-left" not in page.changes(), "back to what the file says"


def test_a_font_reads_as_three_fields_and_writes_back_unchanged(page):
    font = page.rows["font-0"]
    assert font.family.text() == "JetBrainsMono Nerd Font"
    assert font.size.value() == 10
    assert font.offset.value() == 2
    assert font.value() == "JetBrainsMono Nerd Font:size=10;2"
    assert not font.is_staged(), "a font nobody touched is not a change"

    fallback = page.rows["font-1"]
    assert fallback.extra.text() == "style=Solid", "the descriptor order is kept"
    assert fallback.value() == "Font Awesome 6 Free:style=Solid:size=10;3"

    font.size.setValue(12)
    assert page.changes() == {"font-0": "JetBrainsMono Nerd Font:size=12;2"}


def test_a_font_with_no_size_or_offset_is_written_without_them(page):
    font = page.rows["font-2"]
    font.family.setText("Noto Sans")
    font.size.setValue(0)
    font.offset.setValue(0)
    assert page.changes() == {"font-2": "Noto Sans"}


def test_switching_bars_with_changes_staged_is_refused(page):
    page.rows["height"].control.setText("30")
    page.bar_combo.setCurrentIndex(1)
    assert page.bar == "bar/main"
    assert page.bar_combo.currentText() == "bar/main"
    assert "Apply or discard" in page.note_label.text()


def test_switching_bars_with_nothing_staged_reloads_the_other_bar(page):
    page.bar_combo.setCurrentIndex(1)
    assert page.bar == "bar/second"
    assert page.chain_label.text() == "inherits bar/main"
    assert page.rows["bottom"].control.currentText() == "true"


def test_nothing_staged_plans_nothing(page):
    assert page.changes() == {}
    assert page.plan() == []


def test_the_window_has_a_polybar_page_and_sends_its_edits_to_polybar(window):
    titles = [window.sidebar.item(i).text() for i in range(window.sidebar.count())]
    assert "Polybar" in titles
    assert isinstance(window.polybar_bar_page, PolybarBarPage)

    window.polybar_bar_page.rows["height"].control.setText("30")
    edits = window.plan()
    assert len(edits) == 1
    assert str(edits[0].path) == str(window.polybar.primary)
    assert window._owner(edits) is window.polybar, (
        "polybar's apply restarts the bar and rolls back when no bar comes up"
    )
    verdict = window.polybar.validate_edit(edits[0])
    assert verdict.ok


def test_a_polybar_change_and_an_i3_change_are_not_applied_together(window):
    window.polybar_bar_page.rows["height"].control.setText("30")
    rows = {
        row.setting.name: row
        for page in window.pages
        if hasattr(page, "group")
        for row in page.rows
    }
    rows["font"].control.setText("pango: Iosevka 10")
    assert len(window.staged()) == 2
    with pytest.raises(ValueError, match="restarted and checked on their own"):
        window.plan()


def test_a_picked_colour_is_a_staged_change(page):
    background = page.rows["background"]
    assert background.control.value() == "#1e1e2e"
    background.control.set_value("#181825")
    assert page.changes() == {"background": "#181825"}


def test_the_module_choices_include_names_the_bar_uses_without_a_section(page):
    choices = [
        page.rows["modules-left"].choices.itemText(i)
        for i in range(page.rows["modules-left"].choices.count())
    ]
    assert "i3" in choices, "i3 is named in modules-left but has no [module/i3] section"
    assert "cpu" in choices


# -- the module page ------------------------------------------------------


@pytest.fixture
def modules_page(qapp, tmp_path):
    from i3paw.ui.polybar_module_page import PolybarModulePage

    return PolybarModulePage(polybar_session(tmp_path))


def test_the_module_page_lists_the_sections_with_their_types(modules_page):
    listed = [
        modules_page.list.item(i).text() for i in range(modules_page.list.count())
    ]
    assert listed == ["cpu    internal/cpu", "date    internal/date", "memory    internal/memory"]
    assert modules_page.module == "cpu"
    assert modules_page.title.text() == "[module/cpu]"


def test_a_module_shows_exactly_the_options_it_reads(modules_page):
    from i3paw.schema import modules as module_schema

    cpu = module_schema.BY_NAME["cpu"]
    assert set(modules_page.rows) == set(cpu.keys)
    assert modules_page.rows["warn-percentage"].control.value() == 90
    assert modules_page.rows["label"].text() == "CPU %{F#f38ba8}%percentage%%{F-}", (
        "a label is a format string, so it is edited in the format editor"
    )


def test_an_option_change_stages_one_line_in_that_section(modules_page):
    modules_page.rows["warn-percentage"].control.setValue(75)
    assert modules_page.option_changes() == {"warn-percentage": "75"}
    assert modules_page.staged_count() == 1
    edits = modules_page.plan()
    assert len(edits) == 1
    lines = edits[0].after.splitlines()
    changed = [
        i
        for i, (a, b) in enumerate(zip(edits[0].before.splitlines(), lines))
        if a != b
    ]
    assert len(changed) == 1
    assert lines[changed[0]] == "warn-percentage = 75"
    assert lines.index("warn-percentage = 75") > lines.index("[module/cpu]")


def test_a_new_module_is_staged_with_its_type(modules_page):
    modules_page.new_name.setText("battery")
    modules_page.new_type.setCurrentIndex(
        [modules_page.new_type.itemText(i) for i in range(modules_page.new_type.count())].index(
            "internal/battery"
        )
    )
    modules_page.create()
    assert modules_page.pending[0] == "create"
    edits = modules_page.plan()
    assert "[module/battery]\ntype = internal/battery" in edits[0].after


def test_the_removal_confirmation_names_the_section_and_its_options(modules_page):
    message = modules_page.remove_message()
    assert "[module/cpu]" in message
    assert "6 options" in message, message
    assert ".bak" in message


def test_removing_a_module_a_bar_names_says_where_it_is_named(modules_page):
    modules_page._remove_staged()
    assert modules_page.pending is None
    assert "modules-right" in modules_page.status.text()
    assert "will not start" in modules_page.status.text()


def test_switching_modules_with_an_option_staged_is_refused(modules_page):
    modules_page.rows["warn-percentage"].control.setValue(75)
    modules_page.list.setCurrentRow(1)
    assert modules_page.module == "cpu"
    assert "Apply or discard" in modules_page.status.text()


def test_two_polybar_pages_staged_at_once_are_refused(window):
    window.polybar_bar_page.rows["height"].control.setText("30")
    window.polybar_module_page.rows["warn-percentage"].control.setValue(75)
    with pytest.raises(ValueError, match="more than one page"):
        window.plan()
