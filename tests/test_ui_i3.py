"""The window, rendered offscreen: pages, staging, review, apply.

These tests never touch a real config: they build a session over a copy of
tests/fixtures/i3 in a temporary directory.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.tools.i3 import I3Session
from i3paw.ui.colours_page import ColoursPage
from i3paw.ui.settings_page import GroupPage
from i3paw.ui.shell import MainWindow, ReviewDialog
from i3paw.ui.variables_page import VariablesPage

from conftest import FIXTURES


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


@pytest.fixture
def window(qapp, tmp_path):
    session = session_for(tmp_path)
    win = MainWindow(session, session.guard)
    yield win
    win.close()
    win.deleteLater()


def row(page, key):
    return next(r for r in page.rows if r.key() == key)


def test_the_window_has_a_page_for_each_group_and_two_editors(window):
    titles = [window.sidebar.item(i).text() for i in range(window.sidebar.count())]
    assert titles == [
        "Gaps", "Borders and titles", "Layout", "Focus and mouse",
        "Workspaces and outputs", "Window rules", "Startup", "Text",
        "Files and IPC", "Keys", "Modes", "Bar", "Colours", "Variables", "Blocks",
        "Wallpaper", "Appearance", "Assets", "Looks",
    ]
    assert window.stack.count() == len(titles)


def test_a_fresh_window_has_nothing_staged(window):
    assert window.staged() == {}
    assert not window.review_button.isEnabled()


def test_setting_a_value_stages_exactly_that_row(window):
    page = window.pages[0]
    assert isinstance(page, GroupPage)
    row(page, "gaps:inner").control.setValue(20)
    assert window.staged() == {"Gaps": 1}
    assert window.review_button.isEnabled()
    assert "1 staged change" in window.staged_label.text()


def test_discard_drops_the_staged_change(window):
    page = window.pages[0]
    row(page, "gaps:inner").control.setValue(20)
    window.reload()
    assert window.staged() == {}


def test_the_plan_from_the_window_validates_with_i3(window):
    page = window.pages[0]
    row(page, "gaps:inner").control.setValue(20)
    edits = window.plan()
    assert len(edits) == 1
    verdict = window.session.validate_edit(edits[0])
    assert verdict.ok, verdict.message


def test_the_review_dialog_shows_the_diff_and_the_verdict(qapp, window):
    page = window.pages[0]
    row(page, "gaps:inner").control.setValue(20)
    edits = window.plan()
    verdicts = [window.session.validate_edit(e) for e in edits]
    dialog = ReviewDialog(edits, verdicts, window)
    body = dialog.layout().itemAt(1).widget()
    shown = body.toPlainText()
    assert "gaps inner 20" in shown
    # What the check is called depends on whether i3 is installed here, so the
    # test asks the verdict rather than hard-coding "i3 -C".
    assert verdicts and verdicts[0].checked_by in shown
    assert dialog.apply_button.isEnabled() == all(v.ok for v in verdicts)


def test_colours_page_covers_every_class_and_state(window):
    page = window.colours_page
    assert isinstance(page, ColoursPage)
    assert len(page.lines) == 7 + 11
    assert page.colours() == []


def test_editing_one_swatch_stages_the_whole_line(window):
    page = window.colours_page
    focused = next(line for line in page.lines if line.setting.name == "client.focused")
    focused.buttons["text"].set_value("#cdd6f4")
    focused.edited.emit()
    staged = page.colours()
    assert len(staged) == 1
    setting, value = staged[0]
    assert setting.name == "client.focused"
    assert len(value.split()) == 5
    edits = window.plan()
    line = next(l for l in edits[0].after.splitlines() if l.strip().startswith("client.focused "))
    assert line.split()[3] == "#cdd6f4"


def test_variables_page_lists_the_set_lines(window):
    page = window.variables_page
    assert isinstance(page, VariablesPage)
    names = [row.name for row in page.rows]
    assert "$mod" in names and "$term" in names


def test_editing_a_variable_stages_a_variable_change(window):
    page = window.variables_page
    target = next(r for r in page.rows if r.name == "$term")
    target.field.setText("kitty")
    staged = page.variables()
    assert staged == [("$term", "kitty")]
    edits = window.plan()
    assert "set $term kitty" in edits[0].after


def test_renaming_a_variable_rewrites_every_reference(window):
    page = window.variables_page
    page.renames.append(("$term", "$terminal"))
    edits = window.plan()
    combined = "\n".join(edit.after for edit in edits)
    assert "set $terminal alacritty" in combined
    assert "exec $terminal" in combined
