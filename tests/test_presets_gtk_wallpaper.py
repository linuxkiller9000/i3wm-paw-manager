"""The GTK and wallpaper adapters, against the interface the transaction calls.

These two carry the asset gate: the GTK one because a theme name is a directory
that may not exist, the wallpaper one because an image is a file that may not
exist and a setter is a program that may not be installed. A value that cannot
land comes back as a `Skip` with a sentence a person can read, never as a write
that quietly does nothing.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from i3paw.assets import AssetGate
from i3paw.config.backup import Guard
from i3paw.presets import Adapter, Change, PresetError
from i3paw.presets.gtk_adapter import GtkAdapter
from i3paw.presets.wallpaper_adapter import WallpaperAdapter
from i3paw.tools import wallpaper as wallpaper_tools
from i3paw.tools.gtk import GtkSession
from i3paw.tools.wallpaper import Setter, WallpaperSession

from conftest import FIXTURES

IMAGE = FIXTURES / "images" / "wall.png"

#: feh as this machine would see it if it were installed.
FEH = Setter("feh", "/usr/bin/feh", ("fill", "max", "tile", "center"), True, "name")


class Recorder:
    """Stands in for a wallpaper setter, so no X server is needed."""

    def __init__(self, code: int = 0, err: str = "") -> None:
        self.code = code
        self.err = err
        self.calls: list[list[str]] = []

    def __call__(self, argv):
        self.calls.append(list(argv))
        return subprocess.CompletedProcess(list(argv), self.code, "", self.err)


def home_with(tmp_path: Path, *, theme: str | None = None) -> dict:
    """A HOME with the fixture icon themes, and a GTK theme when asked for."""
    home = tmp_path / "home"
    share = home / ".local" / "share"
    (share / "icons").mkdir(parents=True, exist_ok=True)
    for name in ("Adwaita-like", "Bibata-like"):
        shutil.copytree(FIXTURES / "icons" / name, share / "icons" / name, dirs_exist_ok=True)
    if theme:
        folder = share / "themes" / theme / "gtk-3.0"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "gtk.css").write_text("/* a theme */\n", encoding="utf-8")
    env = {"HOME": str(home), "XDG_DATA_HOME": str(share)}
    return {"env": env, "home": str(home)}


def gtk_adapter(tmp_path: Path, **kw) -> GtkAdapter:
    folder = tmp_path / "gtk3"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "gtk" / "settings.ini", folder / "settings.ini")
    where = home_with(tmp_path, theme="Adwaita-like")
    gate = AssetGate(env=where["env"], home=where["home"])
    session = GtkSession(
        path=folder / "settings.ini",
        guard=Guard(data_root=tmp_path / "data", git=True),
        gate=gate,
        **where,
        **kw,
    )
    return GtkAdapter(session=session)


def wallpaper_adapter(tmp_path: Path, **kw) -> WallpaperAdapter:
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
    kw.setdefault("run", Recorder())
    kw.setdefault("pixmap", lambda: "0x1a00006")
    kw.setdefault("setters", {"feh": FEH})
    session = WallpaperSession(
        path,
        Guard(data_root=tmp_path / "data", git=True),
        gate=AssetGate(env=where["env"], home=where["home"]),
        env={**where["env"], "DISPLAY": ":0"},
        home=where["home"],
        **kw,
    )
    return WallpaperAdapter(session=session)


# -- both are adapters ----------------------------------------------------
def test_both_adapters_answer_the_interface(tmp_path):
    assert isinstance(gtk_adapter(tmp_path), Adapter)
    assert isinstance(wallpaper_adapter(tmp_path), Adapter)


def test_the_gtk_adapter_names_the_component_each_key_belongs_to(tmp_path):
    adapter = gtk_adapter(tmp_path)
    assert adapter.component_for(Change("gtk", "gtk-theme-name", "Adwaita")) == "gtk"
    assert adapter.component_for(Change("gtk", "gtk-icon-theme-name", "Adwaita")) == "icons"
    assert adapter.component_for(Change("gtk", "gtk-cursor-theme-size", "24")) == "cursors"
    assert adapter.component_for(Change("gtk", "gtk-font-name", "Inter 10")) == "fonts"


def test_a_key_gtk_does_not_read_is_refused_by_name(tmp_path):
    adapter = gtk_adapter(tmp_path)
    with pytest.raises(PresetError, match="gtk-monospace-font-name"):
        adapter.component_for(Change("gtk", "gtk-monospace-font-name", "JetBrains Mono 10"))


# -- the GTK adapter plans what it can and skips the rest -----------------
def test_a_theme_that_is_installed_is_planned(tmp_path):
    adapter = gtk_adapter(tmp_path)
    plan = adapter.plan([Change("gtk", "gtk-theme-name", "Adwaita-like")])
    assert not plan.skipped
    assert len(plan.edits) == 1
    assert "gtk-theme-name=Adwaita-like" in plan.edits[0].after


def test_a_theme_that_is_not_installed_is_skipped_with_the_reason(tmp_path):
    adapter = gtk_adapter(tmp_path)
    plan = adapter.plan([Change("gtk", "gtk-theme-name", "No-Such-Theme")])
    assert not plan.edits
    assert len(plan.skipped) == 1
    assert "No-Such-Theme" in plan.skipped[0].reason
    assert plan.skipped[0].component == "gtk"


def test_one_missing_theme_does_not_drop_the_others(tmp_path):
    adapter = gtk_adapter(tmp_path)
    plan = adapter.plan(
        [
            Change("gtk", "gtk-theme-name", "No-Such-Theme"),
            Change("gtk", "gtk-icon-theme-name", "Adwaita-like"),
        ]
    )
    assert len(plan.skipped) == 1
    assert len(plan.edits) == 1
    assert "gtk-icon-theme-name=Adwaita-like" in plan.edits[0].after
    assert "gtk-theme-name=Greybird" in plan.edits[0].after


def test_a_font_that_is_not_on_this_machine_is_skipped_or_resolved(tmp_path):
    adapter = gtk_adapter(tmp_path)
    plan = adapter.plan([Change("gtk", "gtk-font-name", "Inter 10")])
    if plan.skipped:
        assert "Inter" in plan.skipped[0].reason
        return
    assert "gtk-font-name=" in plan.edits[0].after


def test_an_unknown_value_shape_is_refused_not_skipped(tmp_path):
    adapter = gtk_adapter(tmp_path)
    with pytest.raises(PresetError):
        adapter.plan([Change("gtk", "gtk-cursor-theme-size", "not a number")])


def test_writing_then_verifying_reads_the_value_back(tmp_path):
    adapter = gtk_adapter(tmp_path)
    plan = adapter.plan([Change("gtk", "gtk-theme-name", "Adwaita-like")])
    written = adapter.write(plan)
    assert written.files == [plan.edits[0].path]
    adapter.verify(plan)
    plan.edits[0].path.write_text("[Settings]\n", encoding="utf-8")
    with pytest.raises(PresetError, match="does not hold"):
        adapter.verify(plan)


def test_a_restore_puts_the_previous_text_back(tmp_path):
    adapter = gtk_adapter(tmp_path)
    path = adapter.session.path
    before = path.read_text(encoding="utf-8")
    plan = adapter.plan([Change("gtk", "gtk-theme-name", "Adwaita-like")])
    written = adapter.write(plan)
    assert path.read_text(encoding="utf-8") != before
    adapter.restore(written)
    assert path.read_text(encoding="utf-8") == before


def test_the_gtk_notes_say_what_a_theme_name_does_not_reach(tmp_path):
    notes = " ".join(gtk_adapter(tmp_path).notes())
    assert "libadwaita" in notes
    assert "monospace" in notes


# -- the wallpaper adapter ------------------------------------------------
def test_the_wallpaper_adapter_refuses_a_key_it_does_not_know(tmp_path):
    adapter = wallpaper_adapter(tmp_path)
    with pytest.raises(PresetError, match="rotation"):
        adapter.plan([Change("wallpaper", "rotation", "10")])


def test_without_a_setter_nothing_is_available(tmp_path):
    adapter = wallpaper_adapter(tmp_path, setters={})
    availability = adapter.available()
    assert not availability.usable
    assert "feh, xwallpaper and hsetroot" in availability.reason


def test_a_setter_that_is_not_installed_skips_every_entry(tmp_path):
    adapter = wallpaper_adapter(tmp_path)
    adapter.session.setters["feh"] = Setter("feh", "", ("fill",), True, "name")
    plan = adapter.plan(
        [Change("wallpaper", "mode", "max"), Change("wallpaper", "colour", "#101010")]
    )
    assert not plan.edits
    assert len(plan.skipped) == 2
    assert all("feh is not installed" in skip.reason for skip in plan.skipped)


def test_an_image_that_is_not_a_file_is_skipped_with_its_path(tmp_path):
    adapter = wallpaper_adapter(tmp_path)
    plan = adapter.plan([Change("wallpaper", "image", str(tmp_path / "gone.png"))])
    assert not plan.edits
    assert str(tmp_path / "gone.png") in plan.skipped[0].reason


def test_a_mode_the_setter_cannot_do_is_skipped(tmp_path):
    adapter = wallpaper_adapter(tmp_path)
    adapter.session.setters["feh"] = Setter("feh", "/usr/bin/feh", ("fill",), True, "name")
    plan = adapter.plan([Change("wallpaper", "mode", "max")])
    assert not plan.edits
    assert "feh cannot max" in plan.skipped[0].reason


def test_the_write_records_the_choice_and_does_not_touch_the_screen(tmp_path):
    run = Recorder()
    adapter = wallpaper_adapter(tmp_path, run=run)
    plan = adapter.plan([Change("wallpaper", "mode", "max")])
    written = adapter.write(plan)
    assert written.files == [adapter.session.path]
    assert run.calls == []
    assert "mode = max" in adapter.session.path.read_text(encoding="utf-8")


def test_the_reload_is_what_puts_it_on_the_screen(tmp_path):
    run = Recorder()
    adapter = wallpaper_adapter(tmp_path, run=run)
    plan = adapter.plan([Change("wallpaper", "mode", "max")])
    adapter.write(plan)
    adapter.reload()
    assert len(run.calls) == 1
    assert "--no-fehbg" in run.calls[0]


def test_a_screen_without_a_pixmap_fails_the_verification(tmp_path):
    adapter = wallpaper_adapter(tmp_path, pixmap=lambda: "")
    plan = adapter.plan([Change("wallpaper", "mode", "max")])
    adapter.write(plan)
    with pytest.raises(Exception, match="_XROOTPMAP_ID"):
        adapter.verify(plan)


def test_a_restore_puts_the_record_and_the_screen_back(tmp_path):
    run = Recorder()
    adapter = wallpaper_adapter(tmp_path, run=run)
    before = adapter.session.path.read_text(encoding="utf-8")
    plan = adapter.plan([Change("wallpaper", "mode", "max")])
    written = adapter.write(plan)
    adapter.restore(written)
    assert adapter.session.path.read_text(encoding="utf-8") == before
    assert len(run.calls) == 1  # the previous choice, set again


def test_a_running_manager_is_named_as_the_thing_that_undoes_this(tmp_path, monkeypatch):
    monkeypatch.setattr(wallpaper_tools, "managers_running", lambda **kw: ["variety"])
    notes = " ".join(wallpaper_adapter(tmp_path).notes())
    assert "variety" in notes
    assert "own timer" in notes
