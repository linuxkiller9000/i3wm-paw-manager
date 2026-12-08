"""polybar's bar section: the keys a [bar/name] block takes.

The list comes from polybar 3.7's own config reads: src/components/bar.cpp,
src/components/renderer.cpp and src/x11/tray_manager.cpp. Where the source
states a default it is recorded; where it does not, the entry has no default
rather than a guess.

polybar has no config validator, so this schema is the only thing that can
check these values before they are written.
"""

from __future__ import annotations

from .model import BOOL, COLOR, ENUM, INT, PATH, STRING, Group, Setting

GEOMETRY = "Geometry"
COLOURS = "Colours"
CORNERS = "Corners"
FONTS = "Fonts"
MODULES = "Modules"
SEPARATORS = "Separators"
TRAY = "Tray"
ACTIONS = "Click and scroll"
BEHAVIOUR = "Struts, stacking and IPC"

BAR = ("bar",)


def _s(key: str, label: str, group: str, kind: str = STRING, **kw) -> Setting:
    return Setting(key, label, group, kind, block=BAR, doc=key, **kw)


GEOMETRY_GROUP = Group(
    GEOMETRY,
    "Where the bar sits and how big it is. Sizes take a number, a percentage, "
    "or a percentage with an offset such as 100%:-8.",
    (
        _s("monitor", "Monitor", GEOMETRY, help="Empty means the primary monitor."),
        _s("monitor-fallback", "Fallback monitor", GEOMETRY,
           help="Used when the chosen monitor is not connected."),
        _s("monitor-strict", "Strict monitor", GEOMETRY, BOOL, default="no"),
        _s("monitor-exact", "Exact monitor match", GEOMETRY, BOOL, default="yes"),
        _s("width", "Width", GEOMETRY, default="100%"),
        _s("height", "Height", GEOMETRY, default="24"),
        _s("offset-x", "Horizontal offset", GEOMETRY, default="0"),
        _s("offset-y", "Vertical offset", GEOMETRY, default="0"),
        _s("bottom", "Dock at the bottom", GEOMETRY, BOOL, default="no"),
        _s("spacing", "Spacing", GEOMETRY, default="4",
           help="Gap between the bar's contents and its edge."),
        _s("padding", "Padding", GEOMETRY, default="0"),
        _s("padding-left", "Padding left", GEOMETRY),
        _s("padding-right", "Padding right", GEOMETRY),
        _s("module-margin", "Module margin", GEOMETRY, default="0"),
        _s("module-margin-left", "Module margin left", GEOMETRY),
        _s("module-margin-right", "Module margin right", GEOMETRY),
        _s("dpi", "DPI", GEOMETRY, help="Overrides the DPI polybar reads from X."),
        _s("dpi-x", "DPI x", GEOMETRY),
        _s("dpi-y", "DPI y", GEOMETRY),
        _s("locale", "Locale", GEOMETRY),
        _s("fixed-center", "Fixed centre", GEOMETRY, BOOL, default="yes",
           help="Keep the centre modules centred even when the sides differ in width."),
    ),
)

COLOUR_GROUP = Group(
    COLOURS,
    "Bar colours. Hex with or without alpha: #RRGGBB or #AARRGGBB.",
    (
        _s("background", "Background", COLOURS, COLOR, alpha=True),
        _s("foreground", "Foreground", COLOURS, COLOR, alpha=True),
        _s("line-color", "Line colour", COLOURS, COLOR, alpha=True),
        _s("line-size", "Line size", COLOURS, INT, minimum=0, unit=" px"),
        _s("overline-size", "Overline size", COLOURS, INT, minimum=0, unit=" px"),
        _s("underline-size", "Underline size", COLOURS, INT, minimum=0, unit=" px"),
        _s("border-color", "Border colour", COLOURS, COLOR, alpha=True),
        _s("border-size", "Border size", COLOURS, INT, minimum=0, unit=" px"),
    ),
)

CORNER_GROUP = Group(
    CORNERS,
    "Corner radius. radius-top and radius-bottom set a pair at a time, and the "
    "per-corner keys override them.",
    (
        _s("radius", "Radius", CORNERS, INT, minimum=0, unit=" px"),
        _s("radius-top", "Radius top", CORNERS, INT, minimum=0, unit=" px"),
        _s("radius-top-left", "Radius top left", CORNERS, INT, minimum=0, unit=" px"),
        _s("radius-top-right", "Radius top right", CORNERS, INT, minimum=0, unit=" px"),
        _s("radius-bottom", "Radius bottom", CORNERS, INT, minimum=0, unit=" px"),
        _s("radius-bottom-left", "Radius bottom left", CORNERS, INT, minimum=0, unit=" px"),
        _s("radius-bottom-right", "Radius bottom right", CORNERS, INT, minimum=0, unit=" px"),
    ),
)

FONT_GROUP = Group(
    FONTS,
    "Fonts, in the form Family:key=value;offset. font-0 is the primary font; "
    "the rest are fallbacks for glyphs the first one does not have.",
    (
        _s("font-0", "Font 0", FONTS, help="Family:size=10;2, for example."),
        _s("font-1", "Font 1", FONTS),
        _s("font-2", "Font 2", FONTS),
        _s("font-3", "Font 3", FONTS),
        _s("font-4", "Font 4", FONTS),
        _s("font-5", "Font 5", FONTS),
    ),
)

MODULE_GROUP = Group(
    MODULES,
    "Which modules sit where. Names are the part after module/ in their own "
    "section, separated by spaces.",
    (
        _s("modules-left", "Left modules", MODULES, repeatable=True),
        _s("modules-center", "Centre modules", MODULES, repeatable=True),
        _s("modules-right", "Right modules", MODULES, repeatable=True),
        _s("separator", "Separator", MODULES,
           help="Text drawn between modules; a label, so colours can be set with %{F...}."),
    ),
)

SEPARATOR_GROUP = Group(
    SEPARATORS,
    "The separator label's own colours and sizes, when it needs them.",
    (
        _s("separator-foreground", "Separator foreground", SEPARATORS, COLOR),
        _s("separator-background", "Separator background", SEPARATORS, COLOR),
        _s("separator-underline-size", "Separator underline size", SEPARATORS, INT, minimum=0, unit=" px"),
    ),
)

TRAY_GROUP = Group(
    TRAY,
    "The system tray inside the bar.",
    (
        _s("tray-position", "Tray position", TRAY, ENUM, values=("none", "left", "center", "right")),
        _s("tray-size", "Tray size", TRAY, default="66%"),
        _s("tray-padding", "Tray padding", TRAY, INT, minimum=0, unit=" px"),
        _s("tray-spacing", "Tray spacing", TRAY, INT, minimum=0, unit=" px"),
        _s("tray-background", "Tray background", TRAY, COLOR),
        _s("tray-foreground", "Tray foreground", TRAY, COLOR),
        _s("tray-detached", "Detached tray", TRAY, BOOL, default="no"),
        _s("tray-maxsize", "Tray max size", TRAY, INT, minimum=0, unit=" px"),
        _s("tray-scale", "Tray scale", TRAY),
        _s("tray-offset-x", "Tray offset x", TRAY),
        _s("tray-offset-y", "Tray offset y", TRAY),
        _s("tray-transparent", "Transparent tray", TRAY, BOOL, default="no"),
        _s("tray-reversed", "Reversed tray", TRAY, BOOL, default="no"),
    ),
)

ACTION_GROUP = Group(
    ACTIONS,
    "What clicking and scrolling on the bar does. polybar actions are a small "
    "language of their own: #cmd, %{A...}, and the module actions.",
    (
        _s("click-left", "Click left", ACTIONS),
        _s("click-middle", "Click middle", ACTIONS),
        _s("click-right", "Click right", ACTIONS),
        _s("scroll-up", "Scroll up", ACTIONS),
        _s("scroll-down", "Scroll down", ACTIONS),
        _s("double-click-left", "Double click left", ACTIONS),
        _s("double-click-middle", "Double click middle", ACTIONS),
        _s("double-click-right", "Double click right", ACTIONS),
        _s("double-click-interval", "Double click interval", ACTIONS, INT, minimum=0, unit=" ms"),
        _s("cursor-click", "Cursor on click", ACTIONS),
        _s("cursor-scroll", "Cursor on scroll", ACTIONS),
        _s("dim-value", "Dim value", ACTIONS, default="1.0"),
    ),
)

BEHAVIOUR_GROUP = Group(
    BEHAVIOUR,
    "How the bar talks to the window manager and to polybar-msg.",
    (
        _s("enable-struts", "Reserve space", BEHAVIOUR, BOOL, default="yes",
           help="Reserve the bar's space so windows do not cover it."),
        _s("override-redirect", "Override redirect", BEHAVIOUR, BOOL, default="no",
           help="Old name: dock. Leave off unless you know your window manager wants it."),
        _s("wm-restack", "Restack against", BEHAVIOUR, ENUM, values=("", "bspwm", "i3", "ewmh"),
           help="Who the bar asks to be stacked above windows."),
        _s("enable-ipc", "Enable IPC", BEHAVIOUR, BOOL, default="no",
           help="Needed for polybar-msg, and therefore for restarting the bar from here."),
        _s("wm-name", "Window name", BEHAVIOUR,
           help="Defaults to polybar-<name>_<monitor>."),
        _s("inherit", "Inherit from", BEHAVIOUR,
           help="Another bar section whose values this one starts from."),
        _s("include-file", "Include file", BEHAVIOUR, PATH, repeatable=True,
           help="polybar's own include mechanism, read before this section."),
    ),
)

GROUPS = (
    GEOMETRY_GROUP,
    COLOUR_GROUP,
    CORNER_GROUP,
    FONT_GROUP,
    MODULE_GROUP,
    SEPARATOR_GROUP,
    TRAY_GROUP,
    ACTION_GROUP,
    BEHAVIOUR_GROUP,
)

ALL: tuple[Setting, ...] = tuple(s for group in GROUPS for s in group.settings)
BY_KEY = {setting.name: setting for setting in ALL}


def keys() -> tuple[str, ...]:
    return tuple(setting.name for setting in ALL)


def font_parts(value: str) -> tuple[str, str, str]:
    """Split Family:key=value;offset into family, descriptors and offset."""
    text = value.strip()
    offset = ""
    if ";" in text:
        text, offset = text.split(";", 1)
    family, _, rest = text.partition(":")
    return family, rest, offset


def font_size(descriptors: str) -> str:
    """The size= token out of a font's descriptor list, or ""."""
    for part in descriptors.split(":"):
        part = part.strip()
        if part.startswith("size="):
            return part[5:]
    return ""


def font_set_size(descriptors: str, size: str) -> str:
    """Put size=N back where it was, keeping every other descriptor in order."""
    kept: list[str] = []
    placed = False
    for part in descriptors.split(":"):
        part = part.strip()
        if not part:
            continue
        if part.startswith("size="):
            if size:
                kept.append(f"size={size}")
            placed = True
        else:
            kept.append(part)
    if size and not placed:
        kept.append(f"size={size}")
    return ":".join(kept)


def font_value(family: str, descriptors: str, offset: str) -> str:
    """Family:descriptors;offset, with an offset of 0 written as no offset.

    An empty family gives an empty value rather than an invented family name:
    the check refuses a font with no family, and that is a better answer than
    writing one nobody chose.
    """
    text = family.strip()
    if not text:
        return ""
    if descriptors.strip():
        text += ":" + descriptors.strip()
    if offset.strip() and offset.strip().lstrip("-").isdigit() and offset.strip() != "0":
        text += ";" + offset.strip()
    return text


def font_problems(value: str) -> list[str]:
    family, _rest, offset = font_parts(value)
    problems: list[str] = []
    if not family.strip():
        problems.append("a font needs a family name")
    if offset and not offset.strip().lstrip("-").isdigit():
        problems.append(f"{offset!r} is not an offset in pixels")
    return problems
