"""The three pages this piece adds, built offscreen and read as text.

Each page is a report as much as a form: the wallpaper page says which setters
are installed and what will undo the choice, the appearance page says which
daemon owns XSETTINGS, the assets page says what resolved and what did not. A
page that renders the wrong sentence is a page that lies, so the assertions here
are about the words on it.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit

from i3paw.assets import AssetGate
from i3paw.config.backup import Guard
from i3paw.tools import wallpaper as wallpaper_tools
from i3paw.tools.gtk import GtkSession
from i3paw.tools.wallpaper import Setter, WallpaperSession
from i3paw.ui.appearance_page import AppearancePage
from i3paw.ui.assets_page import AssetsPage
from i3paw.ui.wallpaper_page import WallpaperPage

from conftest import FIXTURES

IMAGE = FIXTURES / "images" / "wall.png"

#: feh as this machine would see it if it were installed.
FEH = Setter("feh", "/usr/bin/feh", ("fill", "max", "tile", "center"), True, "name")


def home_with(tmp_path: Path) -> dict:
    home = tmp_path / "home"
    share = home / ".local" / "share"
    (share / "icons").mkdir(parents=True, exist_ok=True)
    for name in ("Adwaita-like", "Bibata-like"):
        shutil.copytree(FIXTURES / "icons" / name, share / "icons" / name, dirs_exist_ok=True)
    env = {"HOME": str(home), "XDG_DATA_HOME": str(share)}
    return {"env": env, "home": str(home)}


class Recorder:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, argv):
        self.calls.append(list(argv))
        return subprocess.CompletedProcess(list(argv), 0, "", "")


def gtk_session(tmp_path: Path) -> GtkSession:
    folder = tmp_path / "gtk3"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "gtk" / "settings.ini", folder / "settings.ini")
    where = home_with(tmp_path)
    return GtkSession(
        path=folder / "settings.ini",
        guard=Guard(data_root=tmp_path / "data", git=True),
        gate=AssetGate(env=where["env"], home=where["home"]),
        **where,
    )


def wallpaper_session(tmp_path: Path) -> WallpaperSession:
    folder = tmp_path / "record"
    folder.mkdir(exist_ok=True)
    path = folder / "wallpaper.ini"
    path.write_text(
        "# i3paw: the wallpaper this app set.\n"
        "[wallpaper]\n"
        "setter = feh\n"
        "mode = fill\n"
        f"image = {IMAGE}\n"
        "colour =\n"
    )
    where = home_with(tmp_path)
    return WallpaperSession(
        path,
        Guard(data_root=tmp_path / "data", git=True),
        gate=AssetGate(env=where["env"], home=where["home"]),
        run=Recorder(),
        pixmap=lambda: "0x1a00006",
        setters={"feh": FEH},
        env={**where["env"], "DISPLAY": ":0"},
        home=where["home"],
    )


def text_of(widget) -> str:
    """Everything the page says, including what is typed in its fields."""
    parts = [label.text() for label in widget.findChildren(QLabel) if label.text()]
    parts += [field.text() for field in widget.findChildren(QLineEdit) if field.text()]
    for combo in widget.findChildren(QComboBox):
        parts += [combo.itemText(index) for index in range(combo.count())]
        if combo.currentText():
            parts.append(combo.currentText())
    return " ".join(parts)


# -- the wallpaper page ---------------------------------------------------
def test_the_wallpaper_page_says_what_it_will_do_and_what_undoes_it(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(wallpaper_tools, "managers_running", lambda **kw: ["variety"])
    page = WallpaperPage(
        wallpaper_session(tmp_path),
        pixmap=lambda: "0x1a00006",
        manager_probe=lambda **kw: ["variety"],
    )
    page.reload()
    words = text_of(page)
    assert "feh" in words
    assert str(IMAGE) in words
    assert "variety" in words


def test_staging_a_mode_is_what_produces_the_edit(qapp, tmp_path):
    session = wallpaper_session(tmp_path)
    page = WallpaperPage(session, pixmap=lambda: "0x1a00006", manager_probe=lambda **kw: [])
    assert page.plan() == []
    page._stage("wallpaper", "mode", "max")
    assert page.is_staged()
    assert page.staged_count() == 1
    edits = page.plan()
    assert len(edits) == 1
    assert "mode = max" in edits[0].after
    assert page.paths() == [session.path]


def test_a_setter_that_is_not_installed_is_named_on_the_page(qapp, tmp_path):
    session = wallpaper_session(tmp_path)
    session.setters["feh"] = Setter("feh", "", ("fill",), True, "name")
    page = WallpaperPage(session, pixmap=lambda: "0x0", manager_probe=lambda **kw: [])
    page.reload()
    words = text_of(page)
    assert "not installed" in words or "no setter" in words


# -- the appearance page --------------------------------------------------
def test_the_appearance_page_lists_the_keys_and_names_the_daemon(qapp, tmp_path):
    session = gtk_session(tmp_path)
    page = AppearancePage(session)
    page.reload()
    words = text_of(page)
    assert "settings.ini" in words
    assert "Greybird" in words
    # With no settings daemon there is nothing to override the file, and the
    # page has to say so rather than leave it out.
    assert "XSETTINGS" in words or "settings daemon" in words


def test_the_appearance_page_stages_nothing_on_its_own(qapp, tmp_path):
    page = AppearancePage(gtk_session(tmp_path))
    assert page.plan() == []
    assert not page.is_staged()


# -- the assets page ------------------------------------------------------
def test_the_assets_page_reports_each_kind_it_was_asked_about(qapp, tmp_path):
    where = home_with(tmp_path)
    gate = AssetGate(env=where["env"], home=where["home"])
    page = AssetsPage(gate, gtk=gtk_session(tmp_path), wallpaper=wallpaper_session(tmp_path))
    page.reload()
    words = text_of(page)
    for expected in ("Inter", "JetBrains Mono", "icon theme", "cursor", "wallpaper"):
        assert expected in words
    assert not page.is_staged()
    assert page.paths() == []


def test_a_font_that_did_not_resolve_is_shown_as_a_gap(qapp, tmp_path):
    where = home_with(tmp_path)
    gate = AssetGate(env=where["env"], home=where["home"])
    page = AssetsPage(gate, gtk=gtk_session(tmp_path))
    page.reload()
    asset = gate.check("font", "Inter")
    if not asset.ok:
        words = text_of(page)
    assert "not installed" in words or "no setter" in words or "missing" in text_of(page)
