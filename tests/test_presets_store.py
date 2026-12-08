"""The look store: shipped, saved, exported and imported.

A look is a file, and these tests are about the four doors a file can come
through: the ones that ship, the one this machine saved, the one written out for
another machine, and the one somebody sent. Three of the four can refuse, and the
refusal is what these tests pin: a shipped look cannot be overwritten, a look that
names a path on this machine is not exported, and a file that is not a look leaves
nothing behind.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from i3paw.presets import store
from i3paw.presets.adapter import Asset, Change, Font, PresetError, Wallpaper
from i3paw.presets.document import Preset, parse

LOOK = """[preset]
id = "catppuccin-mocha"
name = "Catppuccin Mocha"
description = "Warm dark, mauve accents."

[[set]]
tool = "i3"
key = "gaps:inner"
value = "6"

[[set]]
tool = "picom"
section = "options"
key = "corner-radius"
value = "10"

[[font]]
target = "i3.title"
size = 11
family = "Iosevka"

[[asset]]
kind = "icon-theme"
name = "Papirus"

[[wallpaper]]
kind = "generated"
mode = "fill"
"""


def write_look(folder: Path, name: str = "look.toml", text: str = LOOK) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


# -- the document round trip ----------------------------------------------
def test_a_look_written_out_reads_back_the_same():
    preset = parse(LOOK)
    again = parse(store.to_text(preset))
    assert again.id == preset.id
    assert again.name == preset.name
    assert again.description == preset.description
    assert [(c.tool, c.section, c.key, c.value) for c in again.sets] == [
        (c.tool, c.section, c.key, c.value) for c in preset.sets
    ]
    assert [(f.target, f.size, f.family) for f in again.fonts] == [
        (f.target, f.size, f.family) for f in preset.fonts
    ]
    assert [(a.kind, a.name) for a in again.assets] == [
        (a.kind, a.name) for a in preset.assets
    ]
    assert [(w.kind, w.mode) for w in again.wallpapers] == [
        (w.kind, w.mode) for w in preset.wallpapers
    ]


def test_a_value_with_a_quote_or_a_backslash_survives_being_written_out():
    preset = Preset(
        id="odd", name="Odd",
        sets=[Change("dunst", "format", 'a "quoted" \\ thing', section="global")],
    )
    again = parse(store.to_text(preset))
    assert again.sets[0].value == 'a "quoted" \\ thing'


# -- what ships ------------------------------------------------------------
def test_shipped_looks_are_read_from_the_folder_and_marked_shipped(tmp_path):
    folder = tmp_path / "looks"
    write_look(folder, "catppuccin-mocha.toml")
    write_look(folder, "notes.txt", "not a look")
    looks = store.shipped_looks(folder=folder)
    assert [look.id for look in looks] == ["catppuccin-mocha"]
    assert looks[0].shipped is True
    assert str(looks[0]) == "Catppuccin Mocha (shipped)"


def test_a_shipped_look_that_is_not_a_look_is_refused_with_its_line(tmp_path):
    folder = tmp_path / "looks"
    write_look(folder, "broken.toml", "[preset]\nid = \"broken\"\n")
    with pytest.raises(PresetError) as refused:
        store.shipped_looks(folder=folder)
    assert "name" in str(refused.value)


# -- saving on this machine ------------------------------------------------
def test_saving_a_setup_writes_it_where_the_app_reads_setups(tmp_path):
    folder = tmp_path / "saved"
    preset = parse(LOOK)
    path = store.save(preset, folder=folder, shipped_folder=tmp_path / "shipped")
    assert path.name == "catppuccin-mocha.toml"
    looks = store.saved_looks(folder=folder)
    assert [look.id for look in looks] == ["catppuccin-mocha"]
    assert looks[0].shipped is False


def test_a_shipped_look_cannot_be_overwritten_by_saving_over_it(tmp_path):
    shipped = tmp_path / "looks"
    saved = tmp_path / "saved"
    write_look(shipped, "catppuccin-mocha.toml")
    with pytest.raises(PresetError) as refused:
        store.save(parse(LOOK), folder=saved, shipped_folder=shipped)
    assert "ships with the app" in str(refused.value)
    assert not (saved / "catppuccin-mocha.toml").exists()


def test_the_two_lists_are_one_list_with_the_shipped_ones_first(tmp_path):
    folder = tmp_path / "looks"
    write_look(folder, "a.toml", LOOK.replace("catppuccin-mocha", "a").replace("Catppuccin Mocha", "A"))
    write_look(folder, "b.toml", LOOK.replace("catppuccin-mocha", "b").replace("Catppuccin Mocha", "B"))
    names = [look.id for look in store.all_looks(shipped_folder=folder,
                                                saved_folder=tmp_path / "saved")]
    assert names == ["a", "b"]


# -- export ---------------------------------------------------------------
def test_export_refuses_a_value_that_is_a_path_on_one_machine(tmp_path):
    preset = parse(LOOK.replace('value = "10"', 'value = "/home/you/wall.png"'))
    with pytest.raises(PresetError) as refused:
        store.export(preset, tmp_path / "out.toml")
    assert "path on one machine" in str(refused.value)
    assert not (tmp_path / "out.toml").exists()


def test_export_refuses_a_wallpaper_file(tmp_path):
    preset = Preset(id="x", name="X", wallpapers=[Wallpaper("file", "fill", "/tmp/w.png")])
    with pytest.raises(PresetError) as refused:
        store.export(preset, tmp_path / "out.toml")
    assert "wallpaper file" in str(refused.value)


def test_export_writes_a_look_that_can_travel(tmp_path):
    path = store.export(parse(LOOK), tmp_path / "out.toml")
    assert path.read_text(encoding="utf-8").startswith("[preset]")


def test_machine_specific_names_every_reason_not_just_the_first():
    preset = Preset(
        id="x", name="X",
        sets=[Change("i3", "a", "~/x"), Change("i3", "b", "1", file="other.conf")],
        wallpapers=[Wallpaper("file", "fill", "/tmp/w.png")],
    )
    reasons = store.machine_specific(preset)
    assert len(reasons) == 3


# -- import ---------------------------------------------------------------
def test_import_keeps_a_look_someone_sent_and_checks_it_like_a_shipped_one(tmp_path):
    source = write_look(tmp_path / "incoming", "sent.toml")
    folder = tmp_path / "saved"
    look = store.import_file(source, folder=folder)
    assert look.path == folder / "catppuccin-mocha.toml"
    assert look.shipped is False
    assert look.preset.sets[0].key == "gaps:inner"


def test_import_refuses_a_file_that_is_not_a_look_and_leaves_nothing(tmp_path):
    source = write_look(tmp_path / "incoming", "sent.toml", "[preset]\nid = \"x\"\nname = \"X\"\n\n[[set]]\ntool = \"nope\"\nkey = \"k\"\nvalue = \"v\"\n")
    folder = tmp_path / "saved"
    with pytest.raises(PresetError) as refused:
        store.import_file(source, folder=folder)
    assert "not a tool this app manages" in str(refused.value)
    assert not folder.exists() or list(folder.iterdir()) == []


def test_import_refuses_a_key_the_vocabulary_does_not_allow(tmp_path):
    source = write_look(
        tmp_path / "incoming", "sent.toml",
        LOOK.replace('key = "gaps:inner"', 'key = "bindsym"'),
    )
    with pytest.raises(PresetError):
        store.import_file(source, folder=tmp_path / "saved")
