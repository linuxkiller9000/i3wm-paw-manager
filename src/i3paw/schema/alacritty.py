"""alacritty: the keys that decide what a terminal window looks like.

Every entry here is a key alacritty 0.17 documents in ``alacritty(5)``, under the
table it belongs to, with the default that page states. The dotted name is the
whole address (``colors.normal.red``, ``window.padding.x``), so a change, a
preset entry and a row on the page all name the same thing.

Three tables hold their keys inside an inline table in the file rather than as a
section of their own: ``window.padding = { x = 12, y = 12 }``,
``cursor.style = { shape = "Block", blinking = "Off" }`` and
``font.offset = { x = 0, y = 0 }``. ``INLINE`` says which, and ``placement()``
turns a dotted name into the table, key and member that actually get written.

Nothing is invented: where a default is "computed from the normal colours"
(alacritty's ``colors.dim`` when unset) the entry has no default and says so.
"""

from __future__ import annotations

from .model import BOOL, COLOR, ENUM, FLOAT, FONT, INT, STRING, Group, Setting

COLOURS = "Colours"
WINDOW = "Window"
FONT_GROUP = "Font"
CURSOR = "Cursor"

DOC = "https://alacritty.org/config-alacritty"

PRIMARY = "colors.primary"
CURSOR_COLOURS = "colors.cursor"
SELECTION = "colors.selection"
NORMAL = "colors.normal"
BRIGHT = "colors.bright"
DIM = "colors.dim"

COLOUR_NAMES = ("black", "red", "green", "yellow", "blue", "magenta", "cyan", "white")

# Defaults exactly as alacritty(5) states them.
PRIMARY_DEFAULTS = {
    "foreground": "#d8d8d8",
    "background": "#181818",
    "dim_foreground": "#828482",
}
NORMAL_DEFAULTS = {
    "black": "#181818",
    "red": "#ac4242",
    "green": "#90a959",
    "yellow": "#f4bf75",
    "blue": "#6a9fb5",
    "magenta": "#aa759f",
    "cyan": "#75b5aa",
    "white": "#d8d8d8",
}
BRIGHT_DEFAULTS = {
    "black": "#6b6b6b",
    "red": "#c55555",
    "green": "#aac474",
    "yellow": "#feca88",
    "blue": "#82b8c8",
    "magenta": "#c28cb8",
    "cyan": "#93d3c3",
    "white": "#f8f8f8",
}
DIM_DEFAULTS = {
    "black": "#0f0f0f",
    "red": "#712b2b",
    "green": "#5f6f3a",
    "yellow": "#a17e4d",
    "blue": "#456877",
    "magenta": "#704d68",
    "cyan": "#4d7770",
    "white": "#8e8e8e",
}

# Tables whose keys live inside an inline table held by the table before them.
INLINE: frozenset[tuple[str, ...]] = frozenset(
    {
        ("window", "padding"),
        ("cursor", "style"),
        ("font", "offset"),
    }
)


def _colour(name: str, label: str, group: str, default: str, doc: str, help: str = "") -> Setting:
    return Setting(name, label, group, COLOR, default=default, doc=doc, help=help)


def _colour_row(
    table: str, defaults: dict[str, str], group: str, suffix: str = ""
) -> tuple[Setting, ...]:
    return tuple(
        _colour(
            f"{table}.{name}",
            f"{name.capitalize()}{suffix}",
            group,
            defaults.get(name, ""),
            f"{table}.{name}",
        )
        for name in COLOUR_NAMES
    )


PRIMARY_GROUP = Group(
    COLOURS,
    "The 16-colour palette plus the window's own background and text, as "
    "alacritty(5) names them. A preset that sets only some of them leaves the "
    "rest exactly as the file has them.",
    (
        _colour(f"{PRIMARY}.background", "Background", COLOURS, PRIMARY_DEFAULTS["background"], f"{PRIMARY}.background"),
        _colour(f"{PRIMARY}.foreground", "Foreground", COLOURS, PRIMARY_DEFAULTS["foreground"], f"{PRIMARY}.foreground"),
        _colour(
            f"{PRIMARY}.dim_foreground",
            "Dim foreground",
            COLOURS,
            PRIMARY_DEFAULTS["dim_foreground"],
            f"{PRIMARY}.dim_foreground",
            "Used for text drawn dim; computed from the foreground when unset.",
        ),
        _colour(f"{CURSOR_COLOURS}.text", "Cursor text", COLOURS, "", f"{CURSOR_COLOURS}.text",
                "CellForeground or CellBackground are also accepted by alacritty."),
        _colour(f"{CURSOR_COLOURS}.cursor", "Cursor block", COLOURS, "", f"{CURSOR_COLOURS}.cursor",
                "CellForeground or CellBackground are also accepted by alacritty."),
        _colour(f"{SELECTION}.text", "Selection text", COLOURS, "", f"{SELECTION}.text",
                "CellForeground or CellBackground are also accepted by alacritty."),
        _colour(f"{SELECTION}.background", "Selection background", COLOURS, "", f"{SELECTION}.background",
                "CellForeground or CellBackground are also accepted by alacritty."),
    ),
)

NORMAL_GROUP = Group(
    "The eight normal colours",
    "Colours 0 to 7. A terminal program asks for these by number, so a look that "
    "changes them changes every program that draws in that colour.",
    _colour_row(NORMAL, NORMAL_DEFAULTS, COLOURS),
)

BRIGHT_GROUP = Group(
    "The eight bright colours",
    "Colours 8 to 15, used for bold text and for programs that ask for the bright "
    "variants. Upstream ports set these to their own adjusted values rather than "
    "to a lightened normal colour.",
    _colour_row(BRIGHT, BRIGHT_DEFAULTS, COLOURS, " bright"),
)

DIM_GROUP = Group(
    "The eight dim colours",
    "Colours 16 to 23 in the dim table. alacritty computes them from the normal "
    "colours when the file does not set them, so leaving them out is not the same "
    "as leaving them black.",
    _colour_row(DIM, DIM_DEFAULTS, COLOURS, " dim"),
)

WINDOW_GROUP = Group(
    WINDOW,
    "Padding, transparency and decorations. Padding is scaled by DPI; opacity "
    "needs a compositor to show at all (picom, in this app's terms).",
    (
        Setting("window.padding.x", "Padding, left and right", WINDOW, INT, default="0",
                minimum=0, maximum=200, unit=" px", doc="window.padding",
                help="Blank space around the text, in pixels."),
        Setting("window.padding.y", "Padding, top and bottom", WINDOW, INT, default="0",
                minimum=0, maximum=200, unit=" px", doc="window.padding",
                help="Blank space around the text, in pixels."),
        Setting("window.opacity", "Opacity", WINDOW, FLOAT, default="1.0",
                minimum=0.0, maximum=1.0, doc="window.opacity",
                help="1.0 is opaque. Needs a compositor; alacritty only asks for it."),
        Setting("window.dynamic_padding", "Dynamic padding", WINDOW, BOOL, default="false",
                doc="window.dynamic_padding",
                help="Spread the extra space evenly around the text."),
        Setting("window.decorations", "Decorations", WINDOW, ENUM,
                values=("Full", "None", "Transparent", "Buttonless"), default="Full",
                doc="window.decorations",
                note="Transparent and Buttonless are macOS only; on X11 only Full and None do anything."),
    ),
)

FONT_GROUP = Group(
    FONT_GROUP,
    "The terminal's own font slot. A family is written only when it is installed: "
    "fc-match never fails, so the app compares the family it asked for with the "
    "family it got back and leaves the setting alone when they differ.",
    (
        Setting("font.size", "Size", FONT_GROUP, FLOAT, default="11.25",
                minimum=1.0, maximum=200.0, doc="font.size", help="In points."),
        Setting("font.normal.family", "Family", FONT_GROUP, FONT, default="monospace",
                doc="font.normal", help="Written only when the family is installed."),
        Setting("font.normal.style", "Style", FONT_GROUP, STRING, default="Regular",
                doc="font.normal", help="A fontconfig style name such as Regular or Medium."),
        Setting("font.bold.family", "Bold family", FONT_GROUP, FONT, default="",
                doc="font.bold", help="Falls back to the normal family when unset."),
        Setting("font.italic.family", "Italic family", FONT_GROUP, FONT, default="",
                doc="font.italic", help="Falls back to the normal family when unset."),
        Setting("font.bold_italic.family", "Bold italic family", FONT_GROUP, FONT, default="",
                doc="font.bold_italic", help="Falls back to the normal family when unset."),
    ),
)

CURSOR_GROUP = Group(
    CURSOR,
    "The cursor's shape and blink. alacritty keeps both inside one inline table, "
    "cursor.style = { shape = ..., blinking = ... }, so the app edits the members "
    "of that table rather than inventing two keys.",
    (
        Setting("cursor.style.shape", "Shape", CURSOR, ENUM,
                values=("Block", "Underline", "Beam"), default="Block", doc="cursor.style.shape"),
        Setting("cursor.style.blinking", "Blinking", CURSOR, ENUM,
                values=("Never", "Off", "On", "Always"), default="Off", doc="cursor.style.blinking"),
        Setting("cursor.blink_interval", "Blink interval", CURSOR, INT, default="750",
                minimum=1, maximum=10000, unit=" ms", doc="cursor.blink_interval"),
        Setting("cursor.unfocused_hollow", "Hollow when unfocused", CURSOR, BOOL,
                default="true", doc="cursor.unfocused_hollow"),
    ),
)

GROUPS: tuple[Group, ...] = (
    PRIMARY_GROUP,
    NORMAL_GROUP,
    BRIGHT_GROUP,
    DIM_GROUP,
    WINDOW_GROUP,
    FONT_GROUP,
    CURSOR_GROUP,
)

KEYS: tuple[Setting, ...] = tuple(setting for group in GROUPS for setting in group.settings)
BY_KEY: dict[str, Setting] = {setting.name: setting for setting in KEYS}

FONT_KEYS: tuple[str, ...] = tuple(setting.name for setting in KEYS if setting.kind == FONT)
COLOUR_KEYS: tuple[str, ...] = tuple(setting.name for setting in KEYS if setting.kind == COLOR)


def placement(setting: Setting) -> tuple[tuple[str, ...], str, str | None]:
    """The table, the key and (for an inline table) the member to write.

    ``window.padding.x`` is written as ``x`` inside ``padding = { ... }`` under
    ``[window]``, so it is ``(("window",), "padding", "x")``.
    """
    parts = tuple(setting.name.split("."))
    if len(parts) >= 3 and parts[:-1] in INLINE:
        return parts[:-2], parts[-2], parts[-1]
    return parts[:-1], parts[-1], None


def table_of(setting: Setting) -> tuple[str, ...]:
    return placement(setting)[0]


def setting_for(dotted: str) -> Setting | None:
    return BY_KEY.get(dotted)


def doc_url(setting: Setting) -> str:
    return f"{DOC}#{setting.doc}" if setting.doc else DOC


__all__ = [
    "BRIGHT_GROUP",
    "BY_KEY",
    "COLOURS",
    "COLOUR_KEYS",
    "COLOUR_NAMES",
    "CURSOR_GROUP",
    "DIM_GROUP",
    "FONT_GROUP",
    "FONT_KEYS",
    "GROUPS",
    "INLINE",
    "KEYS",
    "NORMAL_GROUP",
    "PRIMARY_GROUP",
    "WINDOW_GROUP",
    "doc_url",
    "placement",
    "setting_for",
    "table_of",
]
