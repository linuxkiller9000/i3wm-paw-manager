"""A tool whose config was not found keeps its page, and the page says why.

The bug this covers: the sidebar entries for picom, polybar, dunst and rofi were
added only when a session existed, so a machine where discovery found no config
showed no notifications page at all and nothing said so. From the outside that
is the same as an app that does not do notifications.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from PySide6.QtWidgets import QLabel

from i3paw.config import paths
from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.tools.i3 import I3Session
from i3paw.ui.missing import MissingPage, state_sentence
from i3paw.ui.shell import MainWindow

from conftest import FIXTURES

DUNSTRC = """[global]
    frame_color = "#1e1e2e"
    font = Monospace 10
"""


def i3_session(tmp_path: Path) -> I3Session:
    folder = tmp_path / "i3"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "i3" / "config", folder / "config")
    discovery = Discovery(
        tool="i3", primary=folder / "config", exists=True, files=[folder / "config"]
    )
    return I3Session(discovery, Guard(data_root=tmp_path / "data", git=True))


@pytest.fixture
def clean_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_CONFIG_DIRS", str(home / "etc-xdg"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local" / "share"))
    return home


def labels(window: MainWindow) -> list[str]:
    return [window.sidebar.item(i).text() for i in range(window.sidebar.count())]


def page_text(page) -> str:
    return " ".join(label.text() for label in page.findChildren(QLabel))


def test_every_gated_tool_keeps_its_sidebar_entry(qapp, tmp_path, clean_home, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/dunst")
    session = i3_session(tmp_path)
    from i3paw.tools.rofi import discover_rofi

    absent = {tool: paths.discover(tool) for tool in ("picom", "polybar", "dunst")}
    absent["rofi"] = discover_rofi()
    window = MainWindow(session, session.guard, absent=absent)
    try:
        found = labels(window)
        for expected in ("picom", "Polybar", "Notifications", "Launcher"):
            assert expected in found, f"{expected} has to be in the sidebar with no config found"
        index = found.index("Notifications")
        page = window.stack.widget(index)
        assert isinstance(page, MissingPage)
        text = page_text(page)
        assert "dunst is installed, but no config file was found" in text
        for candidate in paths.candidates("dunst"):
            assert str(candidate) in text, "the page has to say where it looked"
        assert "notification rules" in text
    finally:
        window.close()
        window.deleteLater()


def test_a_tool_that_is_not_installed_says_so_instead_of_blaming_the_path(
    qapp, tmp_path, clean_home, monkeypatch
):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    session = i3_session(tmp_path)
    window = MainWindow(session, session.guard, absent={"dunst": paths.discover("dunst")})
    try:
        index = labels(window).index("Notifications")
        text = page_text(window.stack.widget(index))
        assert "dunst is not installed on this machine" in text
        assert "no config file was found" not in text
    finally:
        window.close()
        window.deleteLater()


def test_the_two_states_are_different_sentences():
    installed = state_sentence("dunst", True)
    missing = state_sentence("dunst", False)
    assert installed != missing
    assert "not installed" in missing
    assert "no config file was found" in installed


def test_a_picked_path_is_remembered_and_the_real_page_appears(
    qapp, tmp_path, clean_home, monkeypatch
):
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/dunst")
    config = clean_home / "dotfiles" / "dunstrc"
    config.parent.mkdir(parents=True)
    config.write_text(DUNSTRC)
    session = i3_session(tmp_path)
    window = MainWindow(session, session.guard, absent={"dunst": paths.discover("dunst")})
    try:
        assert isinstance(window.stack.widget(labels(window).index("Notifications")), MissingPage)
        window._pick_path("dunst", str(config))
        from i3paw.ui.dunst_page import DunstPage

        assert isinstance(window.stack.widget(labels(window).index("Notifications")), DunstPage)
        saved = json.loads((clean_home / ".local" / "share" / "i3paw" / "settings.json").read_text())
        assert saved["paths"]["dunst"] == str(config)
        assert window.dunst is not None
        assert str(window.dunst.files()[0]) == str(config)
    finally:
        window.close()
        window.deleteLater()
