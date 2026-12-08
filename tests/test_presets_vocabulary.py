"""The vocabulary: what a look may touch, and the sentence for what it may not."""

from __future__ import annotations

import pytest

from i3paw.presets import Change, PresetError
from i3paw.presets.vocabulary import check, check_all, reason


def why(tool, key, section=None):
    return reason(tool, key, section)


# -- what a look may set --------------------------------------------------
@pytest.mark.parametrize(
    "tool,key,section",
    [
        ("i3", "client.focused", "colours"),
        ("i3", "client.background", "colours"),
        ("i3", "gaps_inner", None),
        ("i3", "gaps_outer", None),
        ("i3", "default_border", None),
        ("i3", "default_floating_border", None),
        ("i3", "smart_borders", None),
        ("i3", "hide_edge_borders", None),
        ("i3", "background", "bar"),
        ("i3", "binding_mode", "bar"),
        ("i3", "focused_workspace", "bar"),
        ("i3", "separator_symbol", "bar"),
        ("polybar", "background", "bar/main"),
        ("polybar", "radius", "bar/main"),
        ("polybar", "line-size", "bar/main"),
        ("polybar", "padding-left", "bar/main"),
        ("polybar", "separator", "bar/main"),
        ("polybar", "label-foreground", "module/cpu"),
        ("polybar", "format-prefix-foreground", "module/date"),
        ("picom", "corner-radius", "options"),
        ("picom", "shadow-radius", "options"),
        ("picom", "blur-method", "options"),
        ("picom", "backend", "options"),
        ("picom", "inactive-opacity", "options"),
        ("picom", "animations", "options"),
        ("dunst", "width", "global"),
        ("dunst", "corner_radius", "global"),
        ("dunst", "format", "global"),
        ("dunst", "background", "urgency_low"),
        ("dunst", "frame_color", "urgency_critical"),
    ],
)
def test_these_are_a_look_s_business(tool, key, section):
    assert why(tool, key, section) is None


# -- what it may not ------------------------------------------------------
@pytest.mark.parametrize(
    "tool,key,section,message",
    [
        ("i3", "exec", None, "never changes what runs"),
        ("i3", "exec_always", None, "never changes what runs"),
        ("i3", "bindsym", None, "not what keys do"),
        ("i3", "set", None, "sets values, not names"),
        ("i3", "include", None, "never decides what is loaded"),
        ("i3", "ipc_socket", None, "never decides what is loaded"),
        ("i3", "for_window", None, "window management"),
        ("i3", "workspace", None, "window management"),
        ("i3", "floating_modifier", None, "how he works"),
        ("i3", "font", None, "font slot"),
        ("polybar", "font-0", "bar/main", "font slot"),
        ("polybar", "monitor", "bar/main", "belongs to the machine"),
        ("polybar", "modules-left", "bar/main", "which modules exist"),
        ("polybar", "tray-position", "bar/main", "where the tray sits"),
        ("polybar", "click-left", "bar/main", "what a click does"),
        ("polybar", "enable-ipc", "bar/main", "talks or stacks"),
        ("polybar", "include-file", "bar/main", "never decides what is loaded"),
        ("picom", "logpath", "options", "never decides what is loaded"),
        ("picom", "write-pid-path", "options", "never decides what is loaded"),
        ("picom", "dbus", "options", "talks or stacks"),
        ("picom", "plugins", "options", "never decides what is loaded"),
        ("dunst", "font", "global", "font slot"),
        ("dunst", "icon_theme", "global", "the app checks it is installed"),
        ("dunst", "script", "global", "never changes what runs"),
        ("dunst", "dmenu", "global", "never changes what runs"),
    ],
)
def test_these_are_not(tool, key, section, message):
    assert message in why(tool, key, section)


def test_a_dunst_rule_section_is_out_because_a_rule_is_behaviour():
    assert "behaviour rather than a look" in why("dunst", "appname", "spotify")


def test_a_picom_wintype_block_is_out_because_it_is_per_window_behaviour():
    assert "per-window behaviour" in why("picom", "opacity", "wintypes")


def test_an_i3_mode_block_is_out():
    assert "does not change his modes" in why("i3", "background", "mode/resize")


def test_a_section_a_look_cannot_write_in_says_which_section():
    assert "[bar/main]" in why("i3", "background", "bar/main")


# -- the refusal ----------------------------------------------------------
def test_check_names_the_entry_and_the_reason():
    change = Change(tool="i3", key="exec", value="picom &", line=12)
    with pytest.raises(PresetError) as caught:
        check(change)
    assert "i3 exec" in str(caught.value)
    assert "never changes what runs" in str(caught.value)


def test_check_all_stops_at_the_first_one_and_names_it():
    changes = [
        Change(tool="i3", key="gaps_inner", value="12"),
        Change(tool="polybar", key="modules-left", value="cpu", section="bar/main"),
    ]
    with pytest.raises(PresetError) as caught:
        check_all(changes)
    assert "modules-left" in str(caught.value)
