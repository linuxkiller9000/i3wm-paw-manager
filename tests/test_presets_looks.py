"""The seven shipped looks: one key set, and switching that really switches.

Two promises are tested here, and they are the ones a person feels:

* every shipped look sets the same keys, so choosing one fully determines the
  look state instead of leaving a value behind from the last one;
* applying a look to a clean config gives byte-identical files to applying it on
  top of any other look, which is the only way to know the first promise is true
  rather than merely written down.

A look spans the window manager, the compositor, the bar, notifications, the
launcher, the terminal, GTK's settings and the icon and cursor themes, so the
fixture home here is a machine that has all of them, including the theme
directories the looks name: the asset gate is the real one, and a look naming a
theme nobody installed would show up as a skip.

Nothing is reloaded or verified here: this is about the bytes, and the reload
paths have their own tests.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from i3paw.assets.gate import AssetGate
from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.presets import store
from i3paw.presets.adapters import DunstAdapter, I3Adapter, PicomAdapter, PolybarAdapter
from i3paw.presets.engine import build
from i3paw.presets.gtk_adapter import GtkAdapter
from i3paw.presets.terminal_adapter import TerminalAdapter
from i3paw.tools.dunst import DunstSession
from i3paw.tools.gtk import GtkSession, XSettings
from i3paw.tools.i3 import I3Session
from i3paw.tools.picom import PicomSession
from i3paw.tools.polybar import PolybarSession
from i3paw.tools.rofi import RofiAdapter, RofiSession

from conftest import FIXTURES

SEVEN = [
    "catppuccin-latte", "catppuccin-mocha", "flat", "gruvbox-dark-faded",
    "lightweight", "nord", "tokyo-night",
]

#: Where each tool's config lives under a home directory, and which fixture it
#: comes from.
PLACES = {
    ".config/i3": ("i3", "config"),
    ".config/picom": ("picom", "picom.conf"),
    ".config/polybar": ("polybar", "config.ini"),
    ".config/dunst": ("dunst", "dunstrc"),
    ".config/alacritty": ("alacritty", "alacritty.toml"),
    ".config/gtk-3.0": ("gtk", "settings.ini"),
    ".config/rofi": ("rofi", "config.rasi"),
}


def install_themes(home: Path) -> None:
    """Every theme the shipped looks name, as directories a machine would have."""
    for look in store.shipped_looks():
        for asset in look.preset.assets:
            if asset.kind == "gtk-theme":
                folder = home / ".themes" / asset.name
                (folder / "gtk-3.0").mkdir(parents=True, exist_ok=True)
                (folder / "index.theme").write_text(
                    f"[Desktop Entry]\nType=X-GNOME-Metatheme\nName={asset.name}\n",
                    encoding="utf-8",
                )
                (folder / "gtk-3.0" / "gtk.css").write_text("/* fixture */\n", encoding="utf-8")
            else:
                folder = home / ".icons" / asset.name
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "index.theme").write_text(
                    f"[Icon Theme]\nName={asset.name}\nDirectories=cursors\n", encoding="utf-8"
                )
                if asset.kind == "cursor-theme":
                    (folder / "cursors").mkdir(exist_ok=True)
                    (folder / "cursors" / "left_ptr").write_text("x", encoding="utf-8")


def copy_fixtures(where: Path) -> dict[str, Path]:
    """A clean copy of every fixture config, the way a machine would have them."""
    home = where / "home"
    made = {}
    for target, (folder, main) in PLACES.items():
        dest = home / target
        dest.mkdir(parents=True, exist_ok=True)
        for item in (FIXTURES / folder).iterdir():
            if item.is_file():
                shutil.copy(item, dest / item.name)
        made[folder] = dest / main
    drop = FIXTURES / "dunst" / "dunstrc.d"
    if drop.is_dir():
        (home / ".config/dunst/dunstrc.d").mkdir(exist_ok=True)
        for item in drop.iterdir():
            shutil.copy(item, home / ".config/dunst/dunstrc.d" / item.name)
    install_themes(home)
    fake = where / "bin" / "rofi"
    fake.parent.mkdir(parents=True, exist_ok=True)
    fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake.chmod(0o755)
    return made


def adapters_for(where: Path) -> dict:
    home = where / "home"
    env = {"HOME": str(home), "PATH": str(where / "bin") + os.pathsep + "/usr/bin:/bin"}
    guard = Guard(data_root=where / "data", git=False)
    paths = {name: home / target / main for target, (name, main) in PLACES.items()}
    gtk = GtkAdapter(
        GtkSession(path=paths["gtk"], guard=guard, env=env, home=str(home),
                   xsettings=lambda: XSettings(detail="the test stub has no XSETTINGS manager")),
        guard,
    )
    return {
        "i3": I3Adapter(
            I3Session(Discovery(tool="i3", primary=paths["i3"], exists=True, files=[paths["i3"]]), guard),
            guard,
        ),
        "picom": PicomAdapter(
            PicomSession(
                Discovery(tool="picom", primary=paths["picom"], exists=True, files=[paths["picom"]]),
                guard,
            ),
            guard,
        ),
        "polybar": PolybarAdapter(
            PolybarSession(
                Discovery(
                    tool="polybar", primary=paths["polybar"], exists=True, files=[paths["polybar"]]
                ),
                guard,
                restart=lambda: None,
                running=lambda: True,
            ),
            guard,
        ),
        "dunst": DunstAdapter(
            DunstSession(
                Discovery(tool="dunst", primary=paths["dunst"], exists=True, files=[paths["dunst"]]),
                guard,
                reload=lambda: None,
                running=lambda: True,
            ),
            guard,
        ),
        "gtk": gtk,
        "icons": gtk,
        "cursors": gtk,
        "terminal": TerminalAdapter(env=env, home=str(home), guard=guard),
        "rofi": RofiAdapter(
            RofiSession(
                Discovery(
                    tool="rofi", primary=paths["rofi"], exists=True, files=[paths["rofi"]]
                ),
                guard,
                env=env,
                home=str(home),
                binary=str(where / "bin" / "rofi"),
                # the fixture config names Inter, which this machine may not
                # have; the family check has its own tests, and this one is about
                # the bytes a look writes
                families=["inter", "jetbrains mono", "dejavu sans", "dejavu sans mono"],
            )
        ),
    }


def apply_look(where: Path, preset) -> dict[str, str]:
    """Write a look's plans, then read every file back as text."""
    made = adapters_for(where)
    env = {"HOME": str(where / "home"), "PATH": "/usr/bin:/bin"}
    outcome = build(
        preset,
        made,
        font_reason=lambda family: None,
        gate=AssetGate(env=env, home=str(where / "home")),
    )
    assert outcome.skipped == [], f"{preset.id} was not fully applied: {outcome.skipped}"
    for plan in outcome.plans:
        for edit in plan.edits:
            if edit.changed:
                edit.path.write_text(edit.after, encoding="utf-8")
    return {
        str(path.relative_to(where)): path.read_text(encoding="utf-8")
        for path in sorted(where.rglob("*"))
        if path.is_file() and "data" not in path.relative_to(where).parts
    }


def test_the_seven_looks_are_the_seven_shipped_ones():
    assert [look.id for look in store.shipped_looks()] == SEVEN


def test_every_look_sets_the_same_keys():
    looks = store.shipped_looks()
    key_sets = {
        look.id: {(change.tool, change.section, change.key) for change in look.preset.sets}
        for look in looks
    }
    first = key_sets[SEVEN[0]]
    for look_id, keys in key_sets.items():
        assert keys == first, f"{look_id} sets {len(keys)} keys, {SEVEN[0]} sets {len(first)}"
    font_sets = {look.id: {font.target for font in look.preset.fonts} for look in looks}
    assert len({frozenset(targets) for targets in font_sets.values()}) == 1
    asset_sets = {look.id: {asset.kind for asset in look.preset.assets} for look in looks}
    assert len({frozenset(kinds) for kinds in asset_sets.values()}) == 1


def test_every_look_spans_the_components_a_desktop_is_made_of():
    """A look that skipped a component would be a colour collection again."""
    for look in store.shipped_looks():
        tools = {change.tool for change in look.preset.sets}
        tools |= {font.target.split(".")[0] for font in look.preset.fonts}
        assert tools >= {"i3", "picom", "polybar", "dunst", "rofi", "gtk", "terminal"}, (
            f"{look.id} touches {sorted(tools)}"
        )
        kinds = {asset.kind for asset in look.preset.assets}
        assert kinds == {"gtk-theme", "icon-theme", "cursor-theme"}, f"{look.id} names {kinds}"


def test_applying_a_look_on_top_of_another_gives_the_same_bytes(tmp_path):
    clean: dict[str, dict[str, str]] = {}
    for index, look in enumerate(store.shipped_looks()):
        where = tmp_path / f"clean-{index}"
        where.mkdir(parents=True)
        copy_fixtures(where)
        clean[look.id] = apply_look(where, look.preset)

    for look in store.shipped_looks():
        for other in store.shipped_looks():
            if other.id == look.id:
                continue
            where = tmp_path / f"{other.id}-then-{look.id}"
            where.mkdir(parents=True)
            copy_fixtures(where)
            apply_look(where, other.preset)
            after = apply_look(where, look.preset)
            assert after == clean[look.id], (
                f"{look.id} applied on top of {other.id} does not match {look.id} applied "
                "to a clean config"
            )
