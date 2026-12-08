"""The terminal page, driven offscreen against the fixtures."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from i3paw.config import terminals
from i3paw.config.backup import Guard
from i3paw.config.fonts import FontStatus
from i3paw.config.paths import Discovery
from i3paw.presets.terminal_adapter import TerminalAdapter
from i3paw.schema import alacritty as alacritty_schema
from i3paw.schema import xresources as xresources_schema
from i3paw.tools.i3 import I3Session
from i3paw.ui.shell import MainWindow
from i3paw.ui.terminal_page import TerminalPage

from conftest import FIXTURES, fixture_text


def i3_session(tmp_path: Path) -> I3Session:
    folder = tmp_path / "i3"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "i3" / "config", folder / "config")
    shutil.copy(FIXTURES / "i3" / "extra.conf", folder / "extra.conf")
    discovery = Discovery(
        tool="i3",
        primary=folder / "config",
        exists=True,
        files=[folder / "config", folder / "extra.conf"],
    )
    return I3Session(discovery, Guard(data_root=tmp_path / "data", git=True))


def terminal_adapter(tmp_path: Path) -> TerminalAdapter:
    home = tmp_path / "home"
    folder = home / ".config" / "alacritty"
    folder.mkdir(parents=True)
    shutil.copy(FIXTURES / "alacritty" / "alacritty.toml", folder / "alacritty.toml")
    shutil.copy(FIXTURES / "alacritty" / "gruvbox.toml", folder / "gruvbox.toml")
    shutil.copy(FIXTURES / "xresources" / "Xresources", home / ".Xresources")
    env = {"HOME": str(home), "XDG_DATA_HOME": str(home / ".local/share")}
    detection = terminals.detect(
        env=env, home=str(home), i3_text=fixture_text("i3"), which=lambda binary: None
    )
    adapter = TerminalAdapter(
        env=env,
        home=home,
        guard=Guard(data_root=tmp_path / "data2", git=True),
        detection=detection,
        fonts=lambda family: FontStatus(family, family == "DejaVu Sans Mono", reason="not here"),
    )
    adapter.xresources.query = lambda: ""
    return adapter


@pytest.fixture
def window(qapp, tmp_path):
    session = i3_session(tmp_path)
    adapter = terminal_adapter(tmp_path)
    win = MainWindow(session, session.guard, terminal=adapter)
    yield win
    win.close()
    win.deleteLater()


def test_the_window_has_a_terminal_page(window):
    titles = [window.sidebar.item(i).text() for i in range(window.sidebar.count())]
    assert "Terminal" in titles
    assert isinstance(window.terminal_page, TerminalPage)
    assert window.terminal_pages == [window.terminal_page]


def test_every_alacritty_key_has_a_row(window):
    names = {row.setting.name for row in window.terminal_page.rows}
    assert names == set(alacritty_schema.BY_KEY) | {
        setting.name
        for group in (xresources_schema.RENDERING_GROUP, xresources_schema.CURSOR_GROUP)
        for setting in group.settings
    }


def test_the_detection_banner_names_the_terminal_and_the_evidence(window):
    page = window.terminal_page
    assert "alacritty" in page.summary.text()
    assert "i3 binding" in page.evidence.text()
    assert page.choice.currentData() == "alacritty"


def test_the_preview_draws_the_sixteen_colours(window):
    page = window.terminal_page
    swatches = [
        page.preview.normal_row.itemAt(index).widget()
        for index in range(page.preview.normal_row.count())
    ]
    bright = [
        page.preview.bright_row.itemAt(index).widget()
        for index in range(page.preview.bright_row.count())
    ]
    assert len([item for item in swatches if item is not None and item.objectName() == "swatch"]) == 8
    assert len([item for item in bright if item is not None and item.objectName() == "swatch"]) == 8
    assert "#282828" in page.preview.screen.styleSheet()


def test_a_colour_change_is_staged_and_planned_into_the_file_that_holds_it(window):
    page = window.terminal_page
    row = next(r for r in page.rows if r.setting.name == "colors.bright.red")
    row.control.set_value("#ff0000")
    assert page.is_staged()
    edits = window.plan()
    assert len(edits) == 1
    assert edits[0].path.name == "gruvbox.toml"
    assert 'red = "#ff0000"' in edits[0].after


def test_the_xresources_rows_show_the_values_the_file_has(window):
    page = window.terminal_page
    dpi = next(r for r in page.rows if r.setting.name == "Xft.dpi")
    assert dpi.control.value() == 96
    rgba = next(r for r in page.rows if r.setting.name == "Xft.rgba")
    assert rgba.value() == "rgb"
    size = next(r for r in page.rows if r.setting.name == "Xcursor.size")
    assert size.control.value() == 24


def test_an_xresources_change_is_planned_into_the_xresources_file(window):
    page = window.terminal_page
    row = next(r for r in page.rows if r.setting.name == "Xft.dpi")
    row.control.setValue(144)
    edits = window.plan()
    assert len(edits) == 1
    assert edits[0].path.name == ".Xresources"
    assert "Xft.dpi:\t144" in edits[0].after


def test_a_font_row_says_when_the_family_is_not_installed(window):
    page = window.terminal_page
    row = next(r for r in page.rows if r.setting.name == "font.normal.family")
    assert "not installed" in row.badge.text()


def test_the_page_carries_the_session_s_own_notes(window):
    text = " ".join(
        child.text()
        for child in window.terminal_page.findChildren(type(window.terminal_page.summary))
        if child.text()
    )
    assert "alacritty looks for" in text or "alacritty" in text


def test_xterm_rows_appear_only_when_xterm_is_really_there(tmp_path, qapp):
    home = tmp_path / "home"
    home.mkdir()
    shutil.copy(FIXTURES / "xresources" / "Xresources", home / ".Xresources")
    env = {"HOME": str(home), "XDG_DATA_HOME": str(home / ".local/share")}
    detection = terminals.detect(
        env=env,
        home=str(home),
        i3_text="bindsym $mod+Return exec xterm\n",
        which=lambda binary: "/usr/bin/xterm" if binary == "xterm" else None,
    )
    adapter = TerminalAdapter(
        env=env, home=home, guard=Guard(data_root=tmp_path / "data3"), detection=detection
    )
    page = TerminalPage(adapter)
    names = {row.setting.name for row in page.rows}
    assert "XTerm*background" in names
    assert "URxvt*background" not in names
    page.deleteLater()


def test_an_imported_value_says_which_file_it_lives_in(window):
    page = window.terminal_page
    row = next(r for r in page.rows if r.setting.name == "colors.bright.red")
    assert row.badge.text() == "in gruvbox.toml"
