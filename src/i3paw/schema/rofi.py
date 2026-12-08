"""rofi's theme properties as data, grouped by the widget they belong to.

Everything here is a property rofi documents in ``rofi-theme(5)`` under "Widget
properties", "all widgets", "window", "box", "textbox", "listview", "scrollbar
Properties" and "Overlay widget". Nothing is invented: a name that is not in
that list does not appear below, which is why the page can tell a misspelling
from a property it simply does not edit.

The value shapes are the ones the same page documents: a distance is a number
with ``px``/``em``/``ch``/``mm``/``%`` (or ``calc()``), a colour is CSS as rofi
implements it plus rofi's ``argb:`` form, ``var()`` and ``@name`` links, and a
font is a quoted pango string.

Only the shared kinds from :mod:`.model` are used, so the shared ``validate()``
is what checks every value the UI, the loader and the apply path hand it. Where
a kind's own shape is wrong for rasi (a colour is not always ``#rrggbb``, a
distance is not a whole number) the setting carries a ``pattern`` instead, which
the same ``validate()`` enforces.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import rofi_colours
from .model import BOOL, ENUM, FLOAT, INT, STRING, Setting, validate as validate_setting

# -- value shapes ------------------------------------------------------------

NUMBER = r"-?\d+(?:\.\d+)?"
UNIT = r"(?:px|em|ch|mm|%)?"
DISTANCE = rf"{NUMBER}{UNIT}"

#: A distance: rofi's own units, or a calc() expression.
DISTANCE_RE = rf"^(?:{DISTANCE}|calc\s*\(.*\)|var\s*\(.*\))$"

#: One to four distances, the way padding, margin and border take them.
BOX_RE = rf"^{DISTANCE}(?:\s+{DISTANCE}){{0,3}}$"

#: A colour. rofi takes CSS colours, its own argb: form, and a variable
#: through ``var()`` or ``@name``. A bare word has to be one of rofi's own
#: colour names: its lexer matches any word and then rejects it unless the
#: name is in that table, so ``red`` parses and ``background`` does not.
COLOUR_RE = (
    r"^(?:#[0-9a-fA-F]{3,8}"
    r"|argb:[0-9a-fA-F]{8}"
    r"|(?:rgba?|hsla?|hwb|cmyk)\s*\(.*\)"
    r"|transparent|inherit|none"
    r"|var\s*\(.*\)"
    r"|@[A-Za-z][\w-]*"
    rf"|{rofi_colours.PATTERN})$"
)

#: A quoted pango font string, or a bare family with a size.
FONT_RE = r"""^(?:"[^"]*"|'[^']*'|[A-Za-z][\w .-]*\s+-?\d+(?:\.\d+)?)$"""

#: Text emphasis: the words rofi lists, in any order, with an optional colour.
TEXT_STYLE_RE = (
    r"^(?:(?:bold|italic|underline|strikethrough|uppercase|lowercase|none)\b\s*)+"
    r"(?:#[0-9a-fA-F]{3,8}|rgba?\(.*\)|var\(.*\)|[A-Za-z][\w-]*)?$"
)

#: Properties whose value rofi's lexer only accepts as a quoted string.
#: A bare word in a value position has to be a keyword, a colour name or a
#: number; anything else stops the scanner, so ``transparency: real`` fails and
#: ``transparency: "real"`` is what the manual shows.
QUOTED = frozenset({"font", "transparency", "placeholder", "content", "str"})

LIST_RE = r"^\[.*\]$"
IMAGE_RE = r"^(?:url\s*\(.*\)|linear-gradient\s*\(.*\)|none)$"
TRANSPARENCY_RE = (
    r'^(?:"(?:real|background|screenshot|none|[^"]+\.png)"'
    r'|(?:real|background|screenshot|none|[^\s"]+\.png))$'
)

POSITIONS = (
    "center",
    "north",
    "south",
    "east",
    "west",
    "north east",
    "north west",
    "south east",
    "south west",
)
ORIENTATIONS = ("horizontal", "vertical")
CURSORS = ("default", "pointer", "text")
LINE_STYLES = ("dash", "solid")


# -- helpers -----------------------------------------------------------------


def _distance(name: str, label: str, help: str = "", note: str = "") -> Setting:
    return Setting(
        name=name,
        label=label,
        group="",
        kind=STRING,
        pattern=DISTANCE_RE,
        help=help or "a number with px, em, ch, mm or %, for example 12px",
        note=note,
    )


def _box(name: str, label: str, help: str = "") -> Setting:
    return Setting(
        name=name,
        label=label,
        group="",
        kind=STRING,
        pattern=BOX_RE,
        help=help or "one to four distances: all, vertical/horizontal, or top/right/bottom/left",
    )


def _colour(name: str, label: str, help: str = "", note: str = "") -> Setting:
    return Setting(
        name=name,
        label=label,
        group="",
        kind=STRING,
        pattern=COLOUR_RE,
        help=help or "a colour: #rgb, #rrggbb, #rrggbbaa, rgba(), argb:AARRGGBB, or a name",
        note=note,
    )


#: The two words rofi's lexer accepts where a property takes a boolean
#: (``lexer/theme-lexer.l``: ``(true|false)``). An enum rather than the shared
#: BOOL kind, because the shared one reads and writes ``yes``/``no``, which rasi
#: does not have.
BOOLEANS = ("true", "false")


def _bool(name: str, label: str, help: str = "", note: str = "") -> Setting:
    return Setting(
        name=name,
        label=label,
        group="",
        kind=ENUM,
        values=BOOLEANS,
        help=help or "true or false",
        note=note,
    )


def _int(name: str, label: str, minimum: int = 0, maximum: int = 1000, help: str = "") -> Setting:
    return Setting(
        name=name,
        label=label,
        group="",
        kind=INT,
        minimum=minimum,
        maximum=maximum,
        help=help,
    )


def _enum(name: str, label: str, values: tuple[str, ...], help: str = "", note: str = "") -> Setting:
    return Setting(
        name=name,
        label=label,
        group="",
        kind=ENUM,
        values=values,
        help=help,
        note=note,
    )


def _font(name: str = "font", label: str = "Font") -> Setting:
    return Setting(
        name=name,
        label=label,
        group="",
        kind=STRING,
        pattern=FONT_RE,
        help='a quoted pango font, for example "JetBrains Mono 11"',
        note="written only when the family is installed; see the font check",
    )


#: Every widget rofi themes can carry. ``enabled`` is rofi's own switch for a
#: whole widget, and it is the only property here that changes what is drawn
#: rather than how.
COMMON: tuple[Setting, ...] = (
    _bool("enabled", "Shown", "false hides the widget completely"),
    _box("padding", "Padding", "space inside the border"),
    _box("margin", "Margin", "space outside the border"),
    _box("border", "Border width", "a width per side, or one for all of them"),
    _distance("border-radius", "Corner radius"),
    _colour("background-color", "Background colour"),
    _colour("border-color", "Border colour"),
    Setting(
        name="background-image",
        label="Background image",
        group="",
        kind=STRING,
        pattern=IMAGE_RE,
        help="url(\"file.png\"), a linear-gradient, or none",
    ),
    _enum("cursor", "Mouse cursor", CURSORS, "the cursor shape over this widget"),
)


@dataclass(frozen=True)
class Widget:
    """One selector in the theme, with the properties rofi reads on it."""

    name: str
    label: str
    blurb: str = ""
    settings: tuple[Setting, ...] = field(default_factory=tuple)

    @property
    def all(self) -> tuple[Setting, ...]:
        return COMMON + self.settings


WIDGETS: tuple[Widget, ...] = (
    Widget(
        "window",
        "The launcher window",
        "The outer window: its size, where it sits, and the font everything inherits.",
        (
            _font(),
            Setting(
                name="transparency",
                label="Transparency",
                group="",
                kind=STRING,
                pattern=TRANSPARENCY_RE,
                help="real, background, screenshot, none, or a path to a png",
                note="real transparency needs a compositor; without one it is opaque",
            ),
            _enum("location", "Position on the monitor", POSITIONS),
            _enum("anchor", "Anchor point", POSITIONS),
            _distance("width", "Width"),
            _distance("x-offset", "X offset"),
            _distance("y-offset", "Y offset"),
            _bool("fullscreen", "Fullscreen"),
        ),
    ),
    Widget(
        "mainbox",
        "The main box",
        "The box that holds the entry, the list and the buttons.",
        (
            _distance("spacing", "Spacing"),
            _enum("orientation", "Stacking direction", ORIENTATIONS),
        ),
    ),
    Widget(
        "inputbar",
        "The input bar",
        "The row with the prompt and the entry field.",
        (_distance("spacing", "Spacing"),),
    ),
    Widget(
        "entry",
        "The entry field",
        "What is typed into, and its cursor.",
        (
            _colour("text-color", "Text colour"),
            Setting(
                name="placeholder",
                label="Placeholder",
                group="",
                kind=STRING,
                help="the text shown when nothing is typed",
            ),
            _colour("placeholder-color", "Placeholder colour"),
            _colour("cursor-color", "Cursor colour"),
            _distance("cursor-width", "Cursor width"),
            _bool("blink", "Blinking cursor"),
            _bool("hide-cursor-on-empty", "Hide the cursor when empty"),
            _bool("markup", "Pango markup in the text"),
            _font(),
        ),
    ),
    Widget(
        "prompt",
        "The prompt",
        "The little textbox before the entry field.",
        (
            _colour("text-color", "Text colour"),
            Setting(
                name="content",
                label="Prompt text",
                group="",
                kind=STRING,
                help="what the prompt shows, for example '>'",
            ),
            _font(),
        ),
    ),
    Widget(
        "listview",
        "The list",
        "Rows, columns and the scrollbar switch.",
        (
            _int("lines", "Rows", 1, 200, "how many rows are shown"),
            _int("columns", "Columns", 1, 20, "how many columns are shown"),
            _bool("fixed-height", "Fixed height", "keep the height when filtering"),
            _bool("dynamic", "Grow when filtering"),
            _bool("scrollbar", "Scrollbar"),
            _distance("scrollbar-width", "Scrollbar width"),
            _bool("cycle", "Wrap around at the ends"),
            _bool("reverse", "Reverse the order"),
            _distance("spacing", "Spacing between rows"),
            _enum("layout", "Row layout", ORIENTATIONS, "horizontal is the dmenu look"),
            _enum("flow", "Flow", ORIENTATIONS),
            _bool("fixed-columns", "Keep the column count"),
            _bool("require-input", "Hide the list until something is typed"),
        ),
    ),
    Widget(
        "element",
        "A row",
        "The box around one entry in the list.",
        (
            _distance("spacing", "Spacing"),
            _colour("text-color", "Text colour"),
        ),
    ),
    Widget(
        "element-text",
        "The text of a row",
        "The label inside a row, and how it is emphasised.",
        (
            _colour("text-color", "Text colour"),
            Setting(
                name="highlight",
                label="Highlight",
                group="",
                kind=STRING,
                pattern=TEXT_STYLE_RE,
                help="bold, italic, underline, strikethrough or none, and a colour",
                note="rofi only honours this on element-text",
            ),
            _font(),
            Setting(
                name="vertical-align",
                label="Vertical alignment",
                group="",
                kind=FLOAT,
                minimum=0,
                maximum=1,
                help="0 is the top, 1 is the bottom",
            ),
            Setting(
                name="horizontal-align",
                label="Horizontal alignment",
                group="",
                kind=FLOAT,
                minimum=0,
                maximum=1,
                help="0 is the left, 1 is the right",
            ),
            Setting(
                name="text-transform",
                label="Text transform",
                group="",
                kind=STRING,
                pattern=TEXT_STYLE_RE,
                help="uppercase, lowercase or none",
            ),
        ),
    ),
    Widget(
        "element-icon",
        "The icon in a row",
        "The icon drawn next to the text.",
        (_distance("size", "Icon size"),),
    ),
    Widget(
        "scrollbar",
        "The scrollbar",
        "The handle and the trough.",
        (
            _distance("handle-width", "Handle width"),
            _colour("handle-color", "Handle colour"),
            _bool("handle-rounded-corners", "Rounded handle"),
        ),
    ),
    Widget(
        "button",
        "A mode button",
        "The buttons for each mode, when the mode switcher is shown.",
        (_colour("text-color", "Text colour"),),
    ),
    Widget(
        "overlay",
        "The overlay",
        "The box a temporary message appears in.",
        (_int("timeout", "Visible for", 0, 60000, "milliseconds"),),
    ),
)

BY_NAME: dict[str, Widget] = {widget.name: widget for widget in WIDGETS}

#: Selectors that are not widgets. ``configuration`` holds rofi's behaviour
#: (modi, keybindings, icon theme) and ``*`` holds the theme's variables; the
#: app reads both and writes neither.
NOT_WIDGETS = ("configuration", "*")


def base(selector: str) -> str:
    """The widget a selector names, ignoring its class prefix and its state.

    rasi selectors carry more than an element name: ``#mainbox`` names a widget
    by class, ``#mainbox.listview`` walks a path, and ``element selected.normal``
    appends a state (rofi-theme(5), "State"). The widget whose properties are set
    is the deepest element name in the selector, which is what this returns.
    """
    text = " ".join(selector.split())
    if not text or text.startswith("@"):
        return text
    first = text.split(",")[0].strip().split()[0]
    first = first.lstrip("#")
    return first.rsplit(".", 1)[-1]


def widget(name: str) -> Widget | None:
    return BY_NAME.get(base(name))


def quoted(name: str) -> bool:
    """True when rofi only reads this property's value as a quoted string."""
    return name in QUOTED


def write_value(selector: str, name: str, value: str) -> str:
    """The text to put after ``name:`` in a rasi file.

    A boolean becomes ``true``/``false``: the shared normaliser speaks i3's and
    dunst's ``yes``/``no``, and rasi's lexer does not read those. A string
    property gets its quotes, because rofi will not lex it otherwise.
    """
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text
    setting = setting_for(selector, name)
    if setting is not None and (setting.kind == BOOL or setting.values == BOOLEANS):
        low = text.lower()
        if low in ("1", "yes", "true", "on", "enable", "active"):
            return "true"
        if low in ("0", "no", "false", "off", "disable", "inactive"):
            return "false"
        return text
    if quoted(name):
        return f'"{text}"'
    return text


def setting_for(selector: str, name: str) -> Setting | None:
    """The setting rofi reads for this property on this widget, if the app knows it."""
    found = widget(selector)
    if found is None:
        return None
    for setting in found.all:
        if setting.name == name:
            return setting
    return None


def known_property(selector: str, name: str) -> bool:
    return setting_for(selector, name) is not None


def validate(selector: str, name: str, value: str) -> str | None:
    """The shared validator's verdict on one property value, or None."""
    setting = setting_for(selector, name)
    if setting is None:
        return f"rofi has no {name} on {selector}"
    return validate_setting(setting, value)


def widget_names() -> tuple[str, ...]:
    return tuple(widget.name for widget in WIDGETS)


def properties(selector: str) -> tuple[str, ...]:
    found = widget(selector)
    if found is None:
        return ()
    return tuple(setting.name for setting in found.all)


__all__ = [
    "BOOLEANS",
    "BOX_RE",
    "COLOUR_RE",
    "COMMON",
    "DISTANCE_RE",
    "FONT_RE",
    "NOT_WIDGETS",
    "QUOTED",
    "TEXT_STYLE_RE",
    "WIDGETS",
    "Widget",
    "base",
    "known_property",
    "properties",
    "quoted",
    "setting_for",
    "validate",
    "widget",
    "widget_names",
    "write_value",
]
