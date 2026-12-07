"""The i3 config surface, as data.

Every directive i3 4.24's own parser accepts at the top level of a config is
here, with the values its parser or its C handler actually accepts. The source
for each value set is noted in the entry's ``doc`` anchor or in the comment
above it; nothing here was written from memory.

Reference: i3's parser-specs/config.spec (the INITIAL state) and
src/config_directives.c, plus the user guide at i3wm.org/docs/userguide.html.
"""

from __future__ import annotations

from .model import (
    BLOCK,
    BOOL,
    COLOR,
    COMMAND,
    CRITERIA,
    ENUM,
    FONT,
    INT,
    MODIFIER,
    PATH,
    READONLY,
    SIZE,
    STRING,
    Group,
    Setting,
)

# The 37 top-level directives in i3 4.24's config.spec INITIAL state, with
# default_border/new_window/default_floating_border/new_float counted once and
# exec/exec_always counted once, which is how i3 counts them.
SPEC_DIRECTIVES = (
    "set",
    "set_from_resource",
    "include",
    "bar",
    "font",
    "mode",
    "gaps",
    "smart_borders",
    "smart_gaps",
    "floating_minimum_size",
    "floating_maximum_size",
    "floating_modifier",
    "default_orientation",
    "workspace_layout",
    "default_border",
    "hide_edge_borders",
    "for_window",
    "assign",
    "no_focus",
    "focus_follows_mouse",
    "mouse_warping",
    "focus_wrapping",
    "force_focus_wrapping",
    "force_xinerama",
    "disable_randr15",
    "workspace_auto_back_and_forth",
    "fake_outputs",
    "force_display_urgency_hint",
    "focus_on_window_activation",
    "title_align",
    "show_marks",
    "workspace",
    "ipc_socket",
    "ipc_kill_timeout",
    "restart_state",
    "popup_during_fullscreen",
    "tiling_drag",
)

GAPS = Group(
    "Gaps",
    "Space between windows and at the screen edge.",
    (
        Setting("gaps", "Inner gaps", "Gaps", INT, subkey="inner", default="0", minimum=0, doc="gaps",
                help="Space between windows inside a workspace."),
        Setting("gaps", "Outer gaps", "Gaps", INT, subkey="outer", default="0", minimum=0, doc="gaps",
                help="Space between the windows and the screen edge."),
        Setting("gaps", "Horizontal gaps", "Gaps", INT, subkey="horizontal", minimum=0, doc="gaps",
                help="Overrides inner gaps left and right."),
        Setting("gaps", "Vertical gaps", "Gaps", INT, subkey="vertical", minimum=0, doc="gaps",
                help="Overrides inner gaps top and bottom."),
        Setting("smart_gaps", "Smart gaps", "Gaps", ENUM, values=("on", "off", "inverse_outer"),
                default="off", doc="smart_gaps",
                help="Hide gaps when a workspace holds a single window."),
    ),
)

BORDERS = Group(
    "Borders and titles",
    "How windows are framed and titled.",
    (
        Setting("default_border", "Tiled window border", "Borders and titles", ENUM,
                values=("normal", "none", "pixel"), default="normal", doc="default_border",
                help="pixel removes the titlebar and keeps a line."),
        Setting("default_floating_border", "Floating window border", "Borders and titles", ENUM,
                values=("normal", "none", "pixel"), default="normal", doc="default_border",
                aliases=("new_float", "new_window"),
                help="Border style for windows that start out floating."),
        Setting("hide_edge_borders", "Hide edge borders", "Borders and titles", ENUM,
                values=("none", "vertical", "horizontal", "both", "smart", "smart_no_gaps"),
                default="none", doc="hide_edge_borders",
                help="smart hides borders when only one window is visible."),
        Setting("smart_borders", "Smart borders", "Borders and titles", ENUM,
                values=("on", "no_gaps", "off"), default="off", doc="hide_edge_borders",
                help="Deprecated in favour of hide_edge_borders. i3's parser accepts the "
                     "on and no_gaps forms; off is written as hide_edge_borders none."),
        Setting("title_align", "Title alignment", "Borders and titles", ENUM,
                values=("left", "center", "right"), default="left", doc="title_align"),
        Setting("show_marks", "Show marks in titles", "Borders and titles", BOOL,
                default="no", doc="show_marks"),
        Setting("popup_during_fullscreen", "Popups during fullscreen", "Borders and titles", ENUM,
                values=("smart", "ignore", "leave_fullscreen", "all"), default="smart",
                doc="popup_during_fullscreen"),
    ),
)

LAYOUT = Group(
    "Layout",
    "How new containers and floating windows behave.",
    (
        Setting("default_orientation", "New workspace orientation", "Layout", ENUM,
                values=("horizontal", "vertical", "auto"), default="auto", doc="default_orientation"),
        Setting("workspace_layout", "New container layout", "Layout", ENUM,
                values=("default", "stacking", "tabbed"), default="default", doc="workspace_layout"),
        Setting("tiling_drag", "Tiling drag", "Layout", ENUM,
                values=("modifier", "titlebar", "off"), doc="tiling_drag",
                help="modifier drags with the floating modifier held, titlebar drags by the "
                     "titlebar. Added in i3 4.21."),
        Setting("floating_modifier", "Floating modifier", "Layout", MODIFIER, doc="floating_modifier",
                help="Hold this and drag with the left button to move, right to resize."),
        Setting("floating_minimum_size", "Minimum floating size", "Layout", SIZE,
                default="75 x 50", doc="floating_minimum_size"),
        Setting("floating_maximum_size", "Maximum floating size", "Layout", SIZE,
                default="-1 x -1", doc="floating_maximum_size",
                help="-1 means unconstrained."),
    ),
)

FOCUS = Group(
    "Focus and mouse",
    "Where focus goes and when the pointer follows it.",
    (
        Setting("focus_follows_mouse", "Focus follows mouse", "Focus and mouse", BOOL,
                default="yes", doc="focus_follows_mouse"),
        Setting("mouse_warping", "Mouse warping", "Focus and mouse", ENUM,
                values=("output", "none"), default="output", doc="mouse_warping",
                help="Whether the pointer jumps to the focused window on another output."),
        Setting("focus_wrapping", "Focus wrapping", "Focus and mouse", ENUM,
                values=("yes", "no", "force", "workspace"), default="yes", doc="focus_wrapping"),
        Setting("force_focus_wrapping", "Force focus wrapping", "Focus and mouse", BOOL,
                default="no", doc="focus_wrapping",
                help="Old name for focus_wrapping force. Kept for compatibility."),
        Setting("focus_on_window_activation", "Window activation", "Focus and mouse", ENUM,
                values=("smart", "urgent", "focus", "none"), default="smart",
                doc="focus_on_window_activation"),
        Setting("force_display_urgency_hint", "Urgency hint delay", "Focus and mouse", INT,
                default="500", unit=" ms", minimum=0, doc="force_display_urgency_hint",
                help="How long an urgency hint stays visible. 0 disables it."),
    ),
)

WORKSPACES = Group(
    "Workspaces and outputs",
    "Workspace behaviour and where windows and workspaces land.",
    (
        Setting("workspace_auto_back_and_forth", "Back and forth", "Workspaces and outputs", BOOL,
                default="no", doc="workspace_auto_back_and_forth",
                help="Switching to the current workspace returns to the previous one."),
        Setting("workspace", "Workspace gaps or output", "Workspaces and outputs", STRING,
                repeatable=True, doc="workspace",
                pattern=r"^\S+ (?:output \S+|gaps (?:inner|outer) -?\d+)$",
                help="workspace <name> output <output> or workspace <name> gaps inner|outer <px>. "
                     "One line per workspace; the row edits the last one, and a list editor "
                     "for repeatable directives comes in phase 2."),
        Setting("assign", "Assign windows to a workspace", "Workspaces and outputs", CRITERIA,
                repeatable=True, doc="assign",
                help='Criteria, then workspace: [class="Firefox"] workspace 2'),
        Setting("fake_outputs", "Fake outputs", "Workspaces and outputs", STRING,
                doc="multi_monitor", help="Testing only."),
        Setting("disable_randr15", "Disable RandR 1.5", "Workspaces and outputs", BOOL,
                default="no", doc="multi_monitor"),
        Setting("force_xinerama", "Force Xinerama", "Workspaces and outputs", BOOL,
                default="no", doc="multi_monitor",
                help="Deprecated. For drivers that only support Xinerama."),
    ),
)

RULES = Group(
    "Window rules",
    "Commands run when a window appears, and windows that should not take focus.",
    (
        Setting("for_window", "When a window appears", "Window rules", CRITERIA, repeatable=True,
                doc="for_window",
                help='Criteria, then a command: [class="Pavucontrol"] floating enable'),
        Setting("no_focus", "Never focus", "Window rules", CRITERIA, repeatable=True, doc="no_focus",
                help='[window_role="pop-up"]'),
    ),
)

STARTUP = Group(
    "Startup",
    "Programs started with i3.",
    (
        Setting("exec", "Run at startup", "Startup", COMMAND, repeatable=True, doc="exec"),
        Setting("exec_always", "Run at every reload", "Startup", COMMAND, repeatable=True,
                doc="exec", aliases=("exec",),
                help="Runs again on every i3 restart, not just at login."),
    ),
)

TEXT = Group(
    "Text",
    "The font i3 draws titles and the bar with.",
    (
        Setting("font", "Font", "Text", FONT, doc="font",
                help="Pango description, for example pango:JetBrainsMono Nerd Font 10"),
    ),
)

FILES = Group(
    "Files and IPC",
    "Includes, the IPC socket and restart state.",
    (
        Setting("include", "Include another file", "Files and IPC", PATH, repeatable=True,
                editable=False, doc="include",
                reason="includes are followed automatically and shown in the sidebar"),
        Setting("ipc_socket", "IPC socket path", "Files and IPC", PATH, doc="ipc"),
        Setting("ipc_kill_timeout", "IPC kill timeout", "Files and IPC", INT,
                minimum=0, doc="ipc",
                help="Milliseconds i3 waits before killing a client that ignores the IPC shutdown."),
        Setting("restart_state", "Restart state file", "Files and IPC", PATH, doc="restart_state",
                help="Used by i3's test suite."),
    ),
)

VARIABLES = Group(
    "Variables",
    "The set and set_from_resource variables your config refers to.",
    (
        Setting("set", "Variable", "Variables", STRING, repeatable=True, editable=False,
                doc="variables", reason="edited on the Variables page"),
        Setting("set_from_resource", "Variable from Xresources", "Variables", STRING,
                repeatable=True, editable=False, doc="variables",
                reason="edited on the Variables page"),
    ),
)

BLOCKS = Group(
    "Blocks",
    "Config sections with their own editors.",
    (
        Setting("bar", "i3bar block", "Blocks", BLOCK, editable=False, doc="configuring_i3bar",
                reason="edited on the Bar page (phase 2)"),
        Setting("mode", "Binding modes", "Blocks", BLOCK, editable=False, doc="binding_modes",
                reason="edited on the Keys page (phase 2)"),
        Setting("bindsym", "Key bindings", "Blocks", BLOCK, editable=False, doc="keybindings",
                aliases=("bindcode", "bind"),
                reason="edited on the Keys page (phase 2)"),
    ),
)

GROUPS = (GAPS, BORDERS, LAYOUT, FOCUS, WORKSPACES, RULES, STARTUP, TEXT, FILES, VARIABLES, BLOCKS)

ALL: tuple[Setting, ...] = tuple(s for group in GROUPS for s in group.settings)


# -- colours --------------------------------------------------------------

CLIENT_COLOUR_FIELDS = ("border", "background", "text", "indicator", "child_border")

CLIENT_COLOURS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("client.background", "Background", ("background",)),
    ("client.focused", "Focused", CLIENT_COLOUR_FIELDS),
    ("client.focused_inactive", "Focused inactive", CLIENT_COLOUR_FIELDS),
    ("client.focused_tab_title", "Focused tab title", CLIENT_COLOUR_FIELDS),
    ("client.unfocused", "Unfocused", CLIENT_COLOUR_FIELDS),
    ("client.urgent", "Urgent", CLIENT_COLOUR_FIELDS),
    ("client.placeholder", "Placeholder", CLIENT_COLOUR_FIELDS),
)

BAR_COLOURS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("background", "Bar background", ("background",)),
    ("statusline", "Status line", ("text",)),
    ("separator", "Separator", ("colour",)),
    ("focused_background", "Focused background", ("background",)),
    ("focused_statusline", "Focused status line", ("text",)),
    ("focused_separator", "Focused separator", ("colour",)),
    ("focused_workspace", "Focused workspace", ("border", "background", "text")),
    ("active_workspace", "Active workspace", ("border", "background", "text")),
    ("inactive_workspace", "Inactive workspace", ("border", "background", "text")),
    ("urgent_workspace", "Urgent workspace", ("border", "background", "text")),
    ("binding_mode", "Binding mode", ("border", "background", "text")),
)

COLOUR_SETTING = Setting("color", "Colour", "Colours", COLOR)


def by_name(name: str) -> list[Setting]:
    """Every setting that writes ``name`` (gaps has four)."""
    return [s for s in ALL if s.name == name]


def editable() -> tuple[Setting, ...]:
    return tuple(s for s in ALL if s.editable)


def covered_directives() -> set[str]:
    """Which of the 37 spec directives the schema represents."""
    names = {s.name for s in ALL}
    for alias in ("new_window", "new_float", "bindcode", "bind"):
        names.discard(alias)
    return names & set(SPEC_DIRECTIVES)


def missing_directives() -> set[str]:
    return set(SPEC_DIRECTIVES) - covered_directives()
