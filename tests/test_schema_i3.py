"""The i3 schema: every directive covered, every value plausible.

These are the rules that hold with no i3 installed. The tests that actually
run i3's parser live in test_session_i3.py and are skipped when i3 is absent.
"""

from __future__ import annotations

import pytest

from i3paw.schema import i3 as schema
from i3paw.schema.model import (
    BLOCK,
    BOOL,
    COLOR,
    ENUM,
    INT,
    MODIFIER,
    SIZE,
    STRING,
    validate,
)

# One acceptable value per directive, used here and by the i3 round-trip test.
SAMPLES: dict[str, str] = {
    "gaps": "8",
    "smart_gaps": "on",
    "default_border": "pixel",
    "default_floating_border": "normal",
    "hide_edge_borders": "smart",
    "smart_borders": "on",
    "title_align": "center",
    "show_marks": "yes",
    "popup_during_fullscreen": "leave_fullscreen",
    "default_orientation": "horizontal",
    "workspace_layout": "tabbed",
    "tiling_drag": "modifier",
    "floating_modifier": "Mod4",
    "floating_minimum_size": "75 x 50",
    "floating_maximum_size": "0 x 0",
    "focus_follows_mouse": "yes",
    "mouse_warping": "output",
    "focus_wrapping": "force",
    "force_focus_wrapping": "no",
    "focus_on_window_activation": "smart",
    "force_display_urgency_hint": "500",
    "workspace_auto_back_and_forth": "no",
    "workspace": "1:term output HDMI-1",
    "assign": '[class="XTerm"] 2',
    "fake_outputs": "1920x1080+0+0",
    "disable_randr15": "yes",
    "force_xinerama": "no",
    "for_window": '[class="XTerm"] floating enable',
    "no_focus": '[class="XTerm"]',
    "exec": "true",
    "exec_always": "true",
    "font": "pango:monospace 10",
    "ipc_socket": "/tmp/i3paw-test-ipc",
    "ipc_kill_timeout": "20",
    "restart_state": "/tmp/i3paw-test-restart-state",
}


def sample(setting) -> str | None:
    return SAMPLES.get(setting.name)


def test_every_spec_directive_is_in_the_schema():
    assert schema.missing_directives() == set()
    assert schema.covered_directives() == set(schema.SPEC_DIRECTIVES)


def test_the_directive_list_matches_the_parser_spec():
    # i3 4.24's config.spec, read by hand; a change here means the schema and
    # the docs drifted apart and someone has to look again.
    assert len(schema.SPEC_DIRECTIVES) == 37


def test_every_editable_setting_has_a_sample_and_it_validates():
    missing = [s.name for s in schema.editable() if sample(s) is None]
    assert missing == []
    for setting in schema.editable():
        assert validate(setting, sample(setting)) is None, setting.name


def test_every_setting_has_a_label_a_group_and_a_kind():
    for setting in schema.ALL:
        assert setting.label and setting.group and setting.kind
        if setting.kind == ENUM:
            assert setting.values, setting.name
        if setting.kind in (BLOCK, STRING) and not setting.editable:
            assert setting.reason, setting.name


def test_defaults_are_acceptable_values():
    for setting in schema.ALL:
        if setting.default is not None:
            assert validate(setting, setting.default) is None, setting.name


def test_gaps_is_one_directive_with_four_scopes():
    gaps = schema.by_name("gaps")
    assert {s.subkey for s in gaps} == {"inner", "outer", "horizontal", "vertical"}
    assert len({s.subkey for s in gaps}) == len(gaps)


def test_colours_cover_every_client_class_and_bar_state():
    assert len(schema.CLIENT_COLOURS) == 7
    assert len(schema.BAR_COLOURS) == 11
    names = [name for name, _label, _fields in schema.CLIENT_COLOURS]
    assert names[0] == "client.background"
    assert "client.focused_tab_title" in names
    for _name, _label, fields in schema.CLIENT_COLOURS[1:]:
        assert fields == schema.CLIENT_COLOUR_FIELDS


def test_hide_edge_borders_accepts_the_two_smart_forms():
    setting = schema.by_name("hide_edge_borders")[0]
    assert "smart" in setting.values and "smart_no_gaps" in setting.values


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_no_directive_renders_a_trailing_comment(name):
    """i3 has no inline comments, so a rendered line must never carry one."""
    from i3paw.schema.model import args as render_args

    for setting in schema.by_name(name):
        rendered = render_args(setting, SAMPLES[name])
        assert "  #" not in rendered
        assert " #" not in rendered or setting.kind == COLOR


def test_colour_values_survive_as_the_whole_argument():
    from i3paw.schema.model import args as render_args

    setting = schema.COLOUR_SETTING
    assert render_args(setting, "#1e1e2e") == "#1e1e2e"
    assert validate(setting, "#fff") is None
    assert validate(setting, "#1e1e2e #89b4fa #cdd6f4 #89b4fa #89b4fa") is not None
