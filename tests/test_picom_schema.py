"""The picom schema: the documented options, and nothing invented.

These tests hold the schema to picom's own list rather than to a wish: every
entry names a key picom 13 parses, every enum value is one picom's parser
accepts, and the structures (wintypes, rules, animations) carry exactly the
sizes picom documents.
"""

from __future__ import annotations

from i3paw.schema import picom as schema
from i3paw.schema.model import BOOL, COLOR, ENUM, FLOAT, INT, PATH, STRING, validate


def test_the_eight_groups_are_the_ones_the_brief_names():
    assert [group.name for group in schema.GROUPS] == [
        "Backend and performance",
        "Shadows",
        "Fading",
        "Opacity and dim",
        "Blur",
        "Corners",
        "Brightness and invert",
        "Run control",
    ]


def test_every_option_is_documented_once():
    keys = schema.keys()
    assert len(keys) == len(set(keys))
    assert len(keys) >= 80
    for setting in schema.ALL:
        assert setting.doc, f"{setting.name} has no man page anchor"
        assert setting.group in [group.name for group in schema.GROUPS]


def test_every_kind_has_the_data_its_editor_needs():
    for setting in schema.ALL:
        if setting.kind == ENUM:
            assert setting.values, f"{setting.name} is an enum with no values"
            assert setting.default in setting.values or setting.default is None
        if setting.kind in (INT, FLOAT):
            assert setting.default not in (None, "") or setting.minimum is not None
        if setting.kind == BOOL:
            assert setting.default in (None, "", "yes", "no")
        if setting.kind == COLOR:
            assert validate(setting, "#1e1e2e") is None


def test_ranges_are_the_documented_ones():
    by_key = schema.BY_KEY
    assert by_key["shadow-opacity"].minimum == 0.0
    assert by_key["shadow-opacity"].maximum == 1.0
    assert by_key["corner-radius"].minimum == 0
    assert by_key["max-brightness"].maximum == 1.0
    assert validate(by_key["shadow-opacity"], "1.5") is not None
    assert validate(by_key["corner-radius"], "-2") is not None
    assert validate(by_key["shadow-opacity"], "0.75") is None


def test_the_defaults_that_disagree_with_the_sample_config_say_so():
    by_key = schema.BY_KEY
    assert by_key["shadow-radius"].default == "18"
    assert "12" in by_key["shadow-radius"].note
    assert by_key["use-damage"].default == "yes"
    assert "false" in by_key["use-damage"].note


def test_enum_values_are_the_strings_picom_parses():
    assert schema.BY_KEY["backend"].values == ("xrender", "glx")
    assert schema.BY_KEY["blur-method"].values == ("none", "box", "dual_kawase", "gaussian", "kernel")
    assert schema.BY_KEY["log-level"].values == ("trace", "verbose", "debug", "info", "warn", "error")
    unredir = next(s for s in schema.RULE_ACTIONS if s.name == "unredir")
    assert unredir.values == ("true", "false", "preferred", "passive", "forced")


def test_the_deprecated_keys_are_marked():
    deprecated = {setting.name for setting in schema.ALL if setting.deprecated}
    assert {"glx-no-stencil", "glx-no-rebind-pixmap", "resize-damage", "opengl"} <= deprecated
    assert "shadow-radius" not in deprecated


def test_fifteen_window_types_and_eight_options_each():
    assert len(schema.WINTYPES) == 15
    assert len(set(schema.WINTYPES)) == 15
    assert len(schema.WINTYPE_OPTIONS) == 8
    assert [option.name for option in schema.WINTYPE_OPTIONS] == [
        "shadow",
        "fade",
        "focus",
        "blur-background",
        "full-shadow",
        "redir-ignore",
        "clip-shadow-above",
        "opacity",
    ]
    assert schema.WINTYPE_OPTIONS[-1].kind == FLOAT
    assert all(option.kind == BOOL for option in schema.WINTYPE_OPTIONS[:-1])


def test_ten_triggers_seven_presets_and_their_options():
    assert len(schema.ANIMATION_TRIGGERS) == 10
    assert "geometry" in schema.ANIMATION_TRIGGERS
    assert len(schema.ANIMATION_PRESETS) == 7
    for preset, options in schema.PRESET_OPTIONS.items():
        assert preset in schema.ANIMATION_PRESETS
        assert set(options) <= {"direction", "duration", "scale"}
    assert schema.PRESET_OPTIONS["geometry-change"] == ("duration",)


def test_rule_actions_are_the_keys_picom_documents_in_a_rule():
    names = [setting.name for setting in schema.RULE_ACTIONS]
    assert names[0] == "shadow"
    for expected in ("opacity", "blur-opacity", "dim", "corner-radius", "unredir"):
        assert expected in names
    assert "match" not in names
