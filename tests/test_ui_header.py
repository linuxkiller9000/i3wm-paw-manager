"""The path in the header: the page's own tool, not always the i3 config.

Every page used to show the i3 config path, which is wrong on the picom, polybar
and notification pages and worse when the file it named was not even the one the
page would write.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.tools.dunst import DunstSession
from i3paw.tools.i3 import I3Session
from i3paw.tools.picom import PicomSession
from i3paw.tools.polybar import PolybarSession
from i3paw.ui.shell import MainWindow

from conftest import FIXTURES


def window(tmp_path: Path) -> MainWindow:
    guard = Guard(data_root=tmp_path / "data", git=True)
    folders = {}
    for tool in ("i3", "picom", "polybar", "dunst"):
        folders[tool] = tmp_path / tool
        folders[tool].mkdir()
    shutil.copy(FIXTURES / "i3" / "config", folders["i3"] / "config")
    shutil.copy(FIXTURES / "picom" / "picom.conf", folders["picom"] / "picom.conf")
    shutil.copy(FIXTURES / "polybar" / "config.ini", folders["polybar"] / "config.ini")
    shutil.copy(FIXTURES / "dunst" / "dunstrc", folders["dunst"] / "dunstrc")
    drop = folders["dunst"] / "dunstrc.d"
    drop.mkdir()
    for name in ("10-font", "50-timeout"):
        shutil.copy(FIXTURES / "dunst" / "dunstrc.d" / name, drop / name)

    i3 = I3Session(
        Discovery(tool="i3", primary=folders["i3"] / "config", exists=True,
                  files=[folders["i3"] / "config"]),
        guard,
    )
    picom = PicomSession(
        Discovery(tool="picom", primary=folders["picom"] / "picom.conf", exists=True,
                  files=[folders["picom"] / "picom.conf"]),
        guard,
    )
    picom.picom_bin = None
    polybar = PolybarSession(
        Discovery(tool="polybar", primary=folders["polybar"] / "config.ini", exists=True,
                  files=[folders["polybar"] / "config.ini"]),
        guard,
        restart=lambda: None,
        running=lambda: True,
    )
    dunst = DunstSession(
        Discovery(tool="dunst", primary=folders["dunst"] / "dunstrc", exists=True,
                  files=[folders["dunst"] / "dunstrc", drop / "10-font", drop / "50-timeout"]),
        guard,
        reload=lambda: None,
        running=lambda: True,
    )
    return MainWindow(i3, i3.guard, picom=picom, polybar=polybar, dunst=dunst)


def show(win: MainWindow, title: str) -> str:
    titles = [win.sidebar.item(i).text() for i in range(win.sidebar.count())]
    win.sidebar.setCurrentRow(titles.index(title))
    return win.path_label.text()


def test_the_i3_pages_show_the_i3_config(qapp, tmp_path):
    win = window(tmp_path)
    assert show(win, "Gaps").endswith("i3/config")


def test_the_polybar_pages_show_the_polybar_config(qapp, tmp_path):
    win = window(tmp_path)
    assert show(win, "Polybar").endswith("polybar/config.ini")
    assert show(win, "Polybar modules").endswith("polybar/config.ini")
    assert show(win, "Polybar includes").endswith("polybar/config.ini")


def test_the_picom_pages_show_the_picom_config(qapp, tmp_path):
    win = window(tmp_path)
    assert show(win, "picom").endswith("picom/picom.conf")
    assert show(win, "Rules").endswith("picom/picom.conf")


def test_the_notifications_page_shows_every_file_dunst_reads(qapp, tmp_path):
    win = window(tmp_path)
    text = show(win, "Notifications")
    assert text.startswith(str(tmp_path / "dunst" / "dunstrc"))
    assert "(+2 more files)" in text
    assert "10-font" in win.path_label.toolTip()
    assert "50-timeout" in win.path_label.toolTip()


def test_the_path_follows_the_page_it_is_on(qapp, tmp_path):
    win = window(tmp_path)
    first = show(win, "Notifications")
    second = show(win, "Bar")
    assert first != second
    assert second.endswith("i3/config")
