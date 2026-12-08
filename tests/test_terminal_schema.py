"""The two schemas: every key named, every default valid, every table placed."""

from __future__ import annotations

from i3paw.schema import alacritty, xresources
from i3paw.schema.model import FONT, validate


def test_every_alacritty_key_is_named_once():
    names = [setting.name for setting in alacritty.KEYS]
    assert len(names) == len(set(names))
    assert len(alacritty.KEYS) == 46


def test_every_alacritty_default_passes_its_own_validation():
    for setting in alacritty.KEYS:
        if not setting.default:
            continue
        assert validate(setting, setting.default) is None, setting.name


def test_every_alacritty_key_has_a_label_and_a_doc_anchor():
    for setting in alacritty.KEYS:
        assert setting.label
        assert setting.doc
        assert alacritty.doc_url(setting).startswith("https://alacritty.org/")


def test_a_plain_key_is_written_in_its_own_table():
    setting = alacritty.BY_KEY["colors.normal.red"]
    assert alacritty.placement(setting) == (("colors", "normal"), "red", None)


def test_a_key_inside_an_inline_table_is_written_as_a_member():
    assert alacritty.placement(alacritty.BY_KEY["window.padding.x"]) == (
        ("window",),
        "padding",
        "x",
    )
    assert alacritty.placement(alacritty.BY_KEY["cursor.style.shape"]) == (
        ("cursor",),
        "style",
        "shape",
    )


def test_the_font_keys_are_the_four_families_and_the_size_is_not_gated():
    assert set(alacritty.FONT_KEYS) == {
        "font.normal.family",
        "font.bold.family",
        "font.italic.family",
        "font.bold_italic.family",
    }
    assert alacritty.BY_KEY["font.size"].kind != FONT


def test_the_sixteen_palette_colours_are_all_there():
    for name in alacritty.COLOUR_NAMES:
        assert f"colors.normal.{name}" in alacritty.BY_KEY
        assert f"colors.bright.{name}" in alacritty.BY_KEY
        assert f"colors.dim.{name}" in alacritty.BY_KEY


def test_a_colour_that_is_not_a_colour_is_refused():
    assert validate(alacritty.BY_KEY["colors.normal.red"], "red") is not None
    assert validate(alacritty.BY_KEY["colors.normal.red"], "#ff0000") is None


def test_opacity_outside_zero_to_one_is_refused():
    assert validate(alacritty.BY_KEY["window.opacity"], "1.4") is not None
    assert validate(alacritty.BY_KEY["window.opacity"], "0.96") is None


def test_a_decoration_alacritty_does_not_know_is_refused():
    assert validate(alacritty.BY_KEY["window.decorations"], "Fancy") is not None
    assert validate(alacritty.BY_KEY["window.decorations"], "Full") is None


def test_the_xresources_keys_are_named_once_and_validate():
    names = [setting.name for setting in xresources.KEYS]
    assert len(names) == len(set(names))
    for setting in xresources.KEYS:
        if setting.default:
            assert validate(setting, setting.default) is None, setting.name


def test_xterm_and_urxvt_each_have_sixteen_colours():
    assert len(xresources.palette(xresources.XTERM)) == 16
    assert len(xresources.palette(xresources.URXVT)) == 16
    assert xresources.palette(xresources.XTERM)[0].name == "XTerm*color0"


def test_the_rendering_keys_are_the_ones_fontconfig_reads():
    for name in (
        "Xft.dpi",
        "Xft.antialias",
        "Xft.hinting",
        "Xft.hintstyle",
        "Xft.rgba",
        "Xft.lcdfilter",
    ):
        assert name in xresources.BY_KEY


def test_a_urxvt_font_is_written_as_an_xft_specification():
    setting = xresources.BY_KEY["URxvt.font"]
    assert validate(setting, "xft:JetBrains Mono:size=11") is None
    assert validate(setting, "JetBrains Mono") is not None
