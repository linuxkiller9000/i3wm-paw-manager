"""The seven shipped looks: one key set, and switching that really switches.

Two promises are tested here, and they are the ones a person feels:

* every shipped look sets the same keys, so choosing one fully determines the
  look state instead of leaving a value behind from the last one;
* applying a look to a clean config gives byte-identical files to applying it on
  top of any other look, which is the only way to know the first promise is true
  rather than merely written down.

Nothing is reloaded or verified here: this is about the bytes, and the reload
paths have their own tests.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.presets import store
from i3paw.presets.adapters import DunstAdapter, I3Adapter, PicomAdapter, PolybarAdapter
from i3paw.presets.engine import build
from i3paw.tools.dunst import DunstSession
from i3paw.tools.i3 import I3Session
from i3paw.tools.picom import PicomSession
from i3paw.tools.polybar import PolybarSession

from conftest import FIXTURES

SEVEN = [
    "catppuccin-latte", "catppuccin-mocha", "flat", "gruvbox-dark-faded",
    "lightweight", "nord", "tokyo-night",
]


def copy_fixtures(where: Path) -> dict[str, Path]:
    """A clean copy of every fixture config, the way a machine would have them."""
    made = {}
    for tool, main in (("i3", "config"), ("picom", "picom.conf"), ("polybar", "config.ini"),
                       ("dunst", "dunstrc")):
        folder = where / tool
        folder.mkdir(parents=True, exist_ok=True)
        for item in (FIXTURES / tool).iterdir():
            if item.is_file():
                shutil.copy(item, folder / item.name)
        drop = FIXTURES / tool / "dunstrc.d"
        if drop.is_dir():
            (folder / "dunstrc.d").mkdir(exist_ok=True)
            for item in drop.iterdir():
                shutil.copy(item, folder / "dunstrc.d" / item.name)
        made[tool] = folder / main
    return made


def adapters_for(where: Path) -> dict:
    guard = Guard(data_root=where / "data", git=False)
    i3, picom = where / "i3" / "config", where / "picom" / "picom.conf"
    polybar, dunst = where / "polybar" / "config.ini", where / "dunst" / "dunstrc"
    return {
        "i3": I3Adapter(
            I3Session(Discovery(tool="i3", primary=i3, exists=True, files=[i3]), guard), guard
        ),
        "picom": PicomAdapter(
            PicomSession(Discovery(tool="picom", primary=picom, exists=True, files=[picom]), guard),
            guard,
        ),
        "polybar": PolybarAdapter(
            PolybarSession(
                Discovery(tool="polybar", primary=polybar, exists=True, files=[polybar]), guard,
                restart=lambda: None, running=lambda: True,
            ),
            guard,
        ),
        "dunst": DunstAdapter(
            DunstSession(
                Discovery(tool="dunst", primary=dunst, exists=True, files=[dunst]), guard,
                reload=lambda: None, running=lambda: True,
            ),
            guard,
        ),
    }


def apply_look(where: Path, preset) -> dict[str, str]:
    """Write a look's plans, then read every file back as text."""
    made = adapters_for(where)
    outcome = build(preset, made, font_reason=lambda family: None)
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
