"""The keys, modes and bar pages, driven offscreen against the fixture."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.parsers import bindings
from i3paw.tools.i3 import I3Session
from i3paw.ui.bar_page import BarPage
from i3paw.ui.keys_page import BindingDialog, KeyCapture, KeysPage
from i3paw.ui.modes_page import ModesPage
from i3paw.ui.shell import MainWindow

from conftest import FIXTURES


def session_for(tmp_path: Path, extra: str = "") -> I3Session:
    folder = tmp_path / "i3"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "i3" / "config", folder / "config")
    shutil.copy(FIXTURES / "i3" / "extra.conf", folder / "extra.conf")
    if extra:
        with open(folder / "config", "a", encoding="utf-8") as handle:
            handle.write(extra)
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


def test_the_window_has_the_keys_modes_and_bar_pages(window):
    titles = [window.sidebar.item(i).text() for i in range(window.sidebar.count())]
    assert titles[-10:] == [
        "Keys", "Modes", "Bar", "Colours", "Variables", "Blocks",
        "Wallpaper", "Appearance", "Assets", "Looks",
    ]
    assert isinstance(window.keys_page, KeysPage)
    assert isinstance(window.modes_page, ModesPage)
    assert isinstance(window.bar_page, BarPage)


def test_the_keys_table_lists_every_binding(window):
    page = window.keys_page
    assert page.table.rowCount() == len(page.rows)
    keys = {page.table.item(i, 0).text() for i in range(page.table.rowCount())}
    assert "$mod+Return" in keys
    assert "Left" in keys, "bindings inside a mode are listed too"
    assert page.table.item(0, 4).text() == "config"


def test_a_line_the_parser_cannot_read_is_shown_but_not_editable(qapp, tmp_path):
    session = session_for(tmp_path, extra="\nbindsym onlyoneword\n")
    win = MainWindow(session, session.guard)
    page = win.keys_page
    row = next(i for i, r in enumerate(page.rows) if not r.binding.understood)
    assert page.table.item(row, 0).text() == "(not understood)"
    page.select(row)
    assert not page.edit_button.isEnabled()
    assert not page.delete_button.isEnabled()
    win.close()


def test_deleting_a_binding_stages_and_plans(window):
    page = window.keys_page
    row = next(i for i, r in enumerate(page.rows) if r.binding.key == "$mod+Shift+x")
    page.select(row)
    page._delete()
    assert page.is_staged()
    assert "1 binding change" in page.summary()
    edits = window.plan()
    assert "bindsym $mod+Shift+x" not in edits[0].after
    assert "$mod+Return" in edits[0].after


def test_editing_a_binding_through_the_dialog(window):
    page = window.keys_page
    row = next(i for i, r in enumerate(page.rows) if r.binding.key == "$mod+Return")
    original = page.rows[row].binding
    dialog = BindingDialog(original, None, tuple(window.session.modes()), window)
    dialog.capture.setText("$mod+Shift+Return")
    index = dialog.builder.command_combo.findData("kill")
    dialog.builder.command_combo.setCurrentIndex(index)
    binding = dialog.binding()
    assert binding.key == "$mod+Shift+Return"
    assert binding.command.startswith("kill")
    page.ops.append(("edit", page.rows[row], binding))
    edits = window.plan()
    assert "bindsym $mod+Shift+Return kill" in edits[0].after


def test_adding_a_binding_inside_a_mode(window):
    page = window.keys_page
    dialog = BindingDialog(None, "resize", tuple(window.session.modes()), window)
    dialog.capture.setText("Up")
    index = dialog.builder.command_combo.findData("resize")
    dialog.builder.command_combo.setCurrentIndex(index)
    form = dialog.builder.form_combo.findText("resize")
    dialog.builder.form_combo.setCurrentIndex(form)
    dialog.builder.values["way"].setCurrentText("grow")
    dialog.builder.values["direction"].setCurrentText("height")
    page.ops.append(("add", dialog.binding(), "resize"))
    edits = window.plan()
    lines = edits[0].after.splitlines()
    added = next(i for i, line in enumerate(lines) if "bindsym Up resize grow height" in line)
    opening = max(i for i, line in enumerate(lines) if line.startswith('mode "resize"'))
    closing = next(i for i, line in enumerate(lines) if i > opening and line == "}")
    assert opening < added < closing


def test_the_key_capture_turns_a_chord_into_a_binding_key(qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent

    capture = KeyCapture()
    event = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_X, Qt.ShiftModifier | Qt.ControlModifier, "x")
    capture.keyPressEvent(event)
    assert capture.text() == "Control+Shift+x"


def test_the_modes_page_shows_how_a_mode_is_entered_and_left(window):
    page = window.modes_page
    assert page.table.rowCount() == 1
    assert page.table.item(0, 0).text() == 'mode "resize"'
    assert page.table.item(0, 1).text() == "3"
    assert "$mod+r" in page.table.item(0, 2).text()
    assert "Return" in page.table.item(0, 3).text()


def test_a_new_mode_is_staged_and_planned(window):
    page = window.modes_page
    page.ops.append(("newmode", "system"))
    page.refresh()
    assert page.table.rowCount() == 2
    edits = window.plan()
    assert 'mode "system" {' in edits[0].after


def test_bar_keys_are_read_from_the_bar_block(window):
    page = window.bar_page
    assert len(page.rows) == 24
    assert len(page.colour_rows) == 11
    names = {row.key() for row in page.rows}
    assert "status_command" in names
    assert page.session.value(next(r.setting for r in page.rows if r.key() == "status_command")) == "i3status"


def test_a_missing_bar_key_is_added_inside_the_bar_block(window):
    page = window.bar_page
    row = next(r for r in page.rows if r.key() == "tray_padding")
    row.control.setValue(4)
    assert "tray_padding" in page.changes()
    edits = window.plan()
    lines = edits[0].after.splitlines()
    added = next(i for i, line in enumerate(lines) if line.strip() == "tray_padding 4 px")
    opening = max(i for i, line in enumerate(lines) if line.strip().startswith("bar {"))
    closing = next(i for i, line in enumerate(lines) if i > opening and line == "}")
    assert opening < added < closing


def test_the_bar_page_and_the_keys_page_cannot_be_applied_together(window):
    window.bar_page.rows[0].control.setText("i3status-rs")
    window.keys_page.ops.append(("delete", next(r for r in window.keys_page.rows if r.binding.key == "$mod+Shift+x")))
    with pytest.raises(ValueError) as error:
        window.plan()
    assert "more than one page" in str(error.value)
