"""The preset document: what it may say, and the refusal that names the line."""

from __future__ import annotations

import pytest

from i3paw.presets.document import DocumentError, load, parse

FULL = '''
[preset]
id = "catppuccin-mocha"
name = "Catppuccin Mocha"
version = 2
description = "Dark, rounded, blurred, soft shadows."
preview = "catppuccin-mocha.png"

[[set]]
tool = "polybar"
section = "bar/main"
key = "background"
value = "#1e1e2e"

[[set]]
tool = "i3"
key = "gaps_inner"
value = "12"

[[font]]
target = "polybar.bar"
size = 10

[[font]]
target = "gtk.ui"
family = "Inter"

[[asset]]
kind = "icon-theme"
name = "Papirus-Dark"
on_missing = "fail"

[[wallpaper]]
kind = "generated"
mode = "fill"
'''


def test_a_full_document_reads_into_one_preset():
    preset = parse(FULL)
    assert preset.id == "catppuccin-mocha"
    assert preset.name == "Catppuccin Mocha"
    assert preset.version == 2
    assert preset.preview == "catppuccin-mocha.png"
    assert [change.where() for change in preset.sets] == ["polybar [bar/main] background", "i3 gaps_inner"]
    assert preset.sets[0].line == 9  # the [[set]] header
    assert [font.target for font in preset.fonts] == ["polybar.bar", "gtk.ui"]
    assert preset.fonts[1].slot == "font:gtk.ui"
    assert preset.assets[0].on_missing == "fail"
    assert preset.wallpapers[0].mode == "fill"


def test_a_preset_says_which_tools_it_reaches():
    preset = parse(FULL)
    assert preset.tools == ["polybar", "i3", "gtk", "wallpaper", "icons"]
    assert "2 keys" in preset.summary()
    assert "2 font slots" in preset.summary()


def test_the_description_is_optional_and_the_defaults_are_stated():
    preset = parse('[preset]\nid = "x"\nname = "X"\n\n[[set]]\ntool = "i3"\nkey = "gaps"\nvalue = "0"\n')
    assert preset.version == 1
    assert preset.description == ""
    assert preset.preview == ""


@pytest.mark.parametrize(
    "text,message",
    [
        ('[preset]\nid = "x"\nname = "X"\n\n[[set]]\ntool = "i3"\nkey = "k"\nvalue = 12\n',
         "quote it"),
        ('[preset]\nid = "x"\nname = "X"\ncolour = "red"\n', "colour is not a key"),
        ('[preset]\nid = "x"\nname = "X"\n\n[[colour]]\ntool = "i3"\n', "not an entry a preset can have"),
        ('[preset]\nid = "x"\nname = "X"\n\n[set]\ntool = "i3"\n', "write [[set]]"),
        ('[preset]\nid = "x"\nname = "X"\n[preset]\nid = "y"\n', "one [preset] table"),
        ('[preset]\nname = "X"\n', "needs id"),
        ('[preset]\nid = "x"\n', "needs name"),
        ('[preset]\nid = "Not A Slug"\nname = "X"\n', "is not an id"),
        ('[preset]\nid = "x"\nname = "X"\nversion = 0\n', "version starts at 1"),
        ('[preset]\nid = "x"\nname = "X"\n\n[[set]]\ntool = "niri"\nkey = "k"\nvalue = "v"\n',
         "not a tool this app manages"),
        ('[preset]\nid = "x"\nname = "X"\n\n[[font]]\ntarget = "i3.nothing"\n', "not a font slot"),
        ('[preset]\nid = "x"\nname = "X"\n\n[[font]]\ntarget = "i3.title"\n', "needs a size, a weight or a family"),
        ('[preset]\nid = "x"\nname = "X"\n\n[[font]]\ntarget = "i3.title"\nsize = "big"\n', "whole number"),
        ('[preset]\nid = "x"\nname = "X"\n\n[[asset]]\nkind = "wallpaper-theme"\nname = "n"\n',
         "not an asset kind"),
        ('[preset]\nid = "x"\nname = "X"\n\n[[asset]]\nkind = "font"\nname = "Inter"\non_missing = "install"\n',
         "never installs"),
        ('[preset]\nid = "x"\nname = "X"\n\n[[wallpaper]]\nkind = "file"\n', "needs a path"),
        ('[preset]\nid = "x"\nname = "X"\n\n[[wallpaper]]\nkind = "generated"\npath = "/tmp/a.png"\n',
         "has no path"),
        ('[preset]\nid = "x"\nname = "X"\n\n[[wallpaper]]\nkind = "generated"\nmode = "zoom"\n',
         "not a wallpaper mode"),
        ('[preset]\nid = "x"\nname = "X"\n', "names nothing to set"),
        ('id = "x"\n', "before any table"),
    ],
)
def test_what_a_document_may_not_say(text, message):
    with pytest.raises(DocumentError) as caught:
        parse(text)
    assert message in str(caught.value)


def test_the_same_key_twice_is_refused_and_both_lines_are_named():
    text = ('[preset]\nid = "x"\nname = "X"\n\n'
            '[[set]]\ntool = "i3"\nkey = "gaps_inner"\nvalue = "0"\n\n'
            '[[set]]\ntool = "i3"\nkey = "gaps_inner"\nvalue = "8"\n')
    with pytest.raises(DocumentError) as caught:
        parse(text)
    assert "is set twice" in str(caught.value)
    assert "line 10" in str(caught.value)
    assert "line 5" in str(caught.value)


def test_a_broken_document_says_which_line_of_the_file_it_is():
    with pytest.raises(DocumentError) as caught:
        parse('[preset]\nid = "x"\nname = "X"\n\n[[set]]\ntool = "i3"\nkey = "k"\nvalue = 3\n')
    assert "line 5" in str(caught.value)


def test_a_missing_file_is_refused_with_its_path(tmp_path):
    with pytest.raises(DocumentError) as caught:
        load(tmp_path / "nope.toml")
    assert "nope.toml" in str(caught.value)


def test_a_file_on_disk_loads_and_remembers_where_it_came_from(tmp_path):
    path = tmp_path / "look.toml"
    path.write_text(FULL, encoding="utf-8")
    preset = load(path, shipped=True)
    assert preset.source == path
    assert preset.shipped
