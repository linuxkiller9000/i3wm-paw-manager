"""i3bar: the keys a bar block takes, and the 11 colour states.

The key list is i3 4.24's parser-specs/config.spec, state BAR. Every entry
carries ``block=("bar",)`` so it is only ever matched or written inside a bar
block: the same word means something else at the top level.
"""

from __future__ import annotations

from .model import BOOL, COLOR, ENUM, INT, MODIFIER, PATH, STRING, Group, Setting

BAR_BLOCK = ("bar",)

GENERAL = Group(
    "Bar",
    "The bar itself: what draws it, what feeds it, and where it sits.",
    (
        Setting("status_command", "Status command", "Bar", STRING, block=BAR_BLOCK,
                doc="status_command", help="Program whose output fills the bar."),
        Setting("i3bar_command", "i3bar command", "Bar", STRING, block=BAR_BLOCK,
                doc="i3bar_command", help="Replaces the default i3bar invocation."),
        Setting("workspace_command", "Workspace command", "Bar", STRING, block=BAR_BLOCK,
                doc="workspace_command", help="Program that prints the workspace buttons."),
        Setting("mode", "Visibility mode", "Bar", ENUM, values=("dock", "hide", "invisible"),
                block=BAR_BLOCK, default="dock", doc="bar_mode"),
        Setting("hidden_state", "Hidden state", "Bar", ENUM, values=("hide", "show"),
                block=BAR_BLOCK, default="hide", doc="hidden_state"),
        Setting("id", "Bar id", "Bar", STRING, block=BAR_BLOCK, doc="bar_id",
                help="Lets commands target this bar."),
        Setting("socket_path", "Socket path", "Bar", PATH, block=BAR_BLOCK, doc="socket_path"),
        Setting("position", "Position", "Bar", ENUM, values=("top", "bottom"),
                block=BAR_BLOCK, default="bottom", doc="bar_position"),
        Setting("output", "Outputs", "Bar", STRING, block=BAR_BLOCK, doc="bar_output",
                help="One output per word; primary or a name."),
        Setting("font", "Font", "Bar", STRING, block=BAR_BLOCK, doc="bar_font"),
        Setting("height", "Height", "Bar", INT, block=BAR_BLOCK, unit=" px", minimum=0,
                doc="bar_height"),
        Setting("padding", "Padding", "Bar", INT, block=BAR_BLOCK, unit=" px", minimum=0,
                doc="bar_padding"),
        Setting("modifier", "Modifier to drag", "Bar", MODIFIER, block=BAR_BLOCK,
                doc="bar_modifier", help="Hold this and scroll to switch workspaces."),
        Setting("verbose", "Verbose", "Bar", BOOL, block=BAR_BLOCK, default="no",
                doc="bar_verbose"),
        Setting("separator_symbol", "Separator symbol", "Bar", STRING, block=BAR_BLOCK,
                doc="bar_separator_symbol"),
        Setting("binding_mode_indicator", "Binding mode indicator", "Bar", BOOL,
                block=BAR_BLOCK, default="yes", doc="bar_binding_mode_indicator"),
    ),
)

TRAY = Group(
    "Tray",
    "The system tray inside the bar.",
    (
        Setting("tray_output", "Tray output", "Tray", STRING, block=BAR_BLOCK,
                doc="tray_output", help="none, primary, or an output name."),
        Setting("tray_padding", "Tray padding", "Tray", INT, block=BAR_BLOCK, unit=" px",
                minimum=0, doc="tray_padding"),
    ),
)

WORKSPACES = Group(
    "Workspace buttons",
    "How the workspace buttons look and behave.",
    (
        Setting("workspace_buttons", "Show workspace buttons", "Workspace buttons", BOOL,
                block=BAR_BLOCK, default="yes", doc="bar_workspace_buttons"),
        Setting("workspace_min_width", "Minimum width", "Workspace buttons", INT,
                block=BAR_BLOCK, unit=" px", minimum=0, doc="bar_workspace_min_width"),
        Setting("strip_workspace_numbers", "Strip numbers", "Workspace buttons", BOOL,
                block=BAR_BLOCK, default="no", doc="strip_workspace_numbers"),
        Setting("strip_workspace_name", "Strip names", "Workspace buttons", BOOL,
                block=BAR_BLOCK, default="no", doc="strip_workspace_name"),
    ),
)

WHEEL = Group(
    "Wheel",
    "What scrolling on the bar does.",
    (
        Setting("wheel_up_cmd", "Wheel up", "Wheel", STRING, block=BAR_BLOCK, doc="bar_wheel",
                help="Command run when the bar is scrolled up."),
        Setting("wheel_down_cmd", "Wheel down", "Wheel", STRING, block=BAR_BLOCK,
                doc="bar_wheel", help="Command run when the bar is scrolled down."),
    ),
)

GROUPS = (GENERAL, TRAY, WORKSPACES, WHEEL)
ALL: tuple[Setting, ...] = tuple(s for group in GROUPS for s in group.settings)


def keys() -> tuple[str, ...]:
    return tuple(setting.name for setting in ALL)


def missing_from_spec(spec_keys: tuple[str, ...]) -> set[str]:
    return set(spec_keys) - set(keys())
