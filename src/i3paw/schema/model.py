"""The setting model every tool's schema is built from.

A schema is data, not code: one entry per setting the tool actually reads, with
the values it accepts, its default, where it is documented, and the kind of
control the UI should draw. Validation lives here so the same rules apply to
the UI, to a config file loaded from disk, and to anything applied later.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Kinds decide both the editor and the validation.
ENUM = "enum"
BOOL = "bool"
INT = "int"
FLOAT = "float"
SIZE = "size"
COLOR = "color"
MODIFIER = "modifier"
CRITERIA = "criteria"
COMMAND = "command"
PATH = "path"
FONT = "font"
STRING = "string"
GRADIENT = "gradient"  # one colour, or two with an optional percentage between
TIME = "time"  # whole seconds; -1 is allowed where a negative makes sense
LENGTH = "length"  # a number, or a (min, max) pair
BLOCK = "block"  # a nested block, edited by its own page
READONLY = "readonly"

COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
# Some tools take alpha as the first pair: #AARRGGBB. i3 does not, so it is
# opted into per setting rather than widened everywhere.
ALPHA_COLOR_RE = re.compile(
    r"^#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$"
)
SIZE_RE = re.compile(r"^-?\d+\s*x\s*-?\d+$")
LENGTH_RE = re.compile(r"^\(\s*\d+\s*,\s*\d+\s*\)$")
INT_RE = re.compile(r"^-?\d+$")
FLOAT_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
MODIFIER_RE = re.compile(r"^(?:Mod[1-5]|Shift|Control|Ctrl|Mod4)(?:\+(?:Mod[1-5]|Shift|Control|Ctrl))?$")

TRUTHY = {"1", "yes", "true", "on", "enable", "active"}
FALSY = {"0", "no", "false", "off", "disable", "inactive"}


@dataclass(frozen=True)
class Setting:
    name: str
    label: str
    group: str
    kind: str
    values: tuple[str, ...] = ()
    default: str | None = None
    unit: str = ""
    minimum: int | None = None
    maximum: int | None = None
    help: str = ""
    repeatable: bool = False
    editable: bool = True
    reason: str = ""
    doc: str = ""
    aliases: tuple[str, ...] = ()
    alpha: bool = False
    subkey: str | None = None  # e.g. gaps inner
    block: tuple[str, ...] = ()  # e.g. ('bar', 'colors')
    colors: int = 1  # for colour settings: how many values on the line
    pattern: str = ""  # optional regex a free-text value must match
    note: str = ""  # a caveat shown next to the control
    deprecated: bool = False  # the tool warns about this one

    @property
    def doc_url(self) -> str:
        return f"https://i3wm.org/docs/userguide.html#{self.doc}" if self.doc else ""


@dataclass(frozen=True)
class Group:
    name: str
    blurb: str = ""
    settings: tuple[Setting, ...] = field(default_factory=tuple)


def validate(setting: Setting, text: str) -> str | None:
    """Return an error message, or None when the value is acceptable."""
    value = text.strip()
    if not setting.editable:
        return f"{setting.name} is not edited here: {setting.reason}"

    if setting.kind in (ENUM,):
        if value not in setting.values:
            return f"{setting.name}: expected one of {', '.join(setting.values)}"
        return None
    if setting.kind == BOOL:
        if value.lower() not in TRUTHY | FALSY:
            return f"{setting.name}: expected yes or no"
        return None
    if setting.kind == INT:
        if not INT_RE.match(value):
            return f"{setting.name}: expected a whole number"
        number = int(value)
        if setting.minimum is not None and number < setting.minimum:
            return f"{setting.name}: must be at least {setting.minimum}"
        if setting.maximum is not None and number > setting.maximum:
            return f"{setting.name}: must be at most {setting.maximum}"
        return None
    if setting.kind == FLOAT:
        if not FLOAT_RE.match(value):
            return f"{setting.name}: expected a number such as 0.75"
        number = float(value)
        if setting.minimum is not None and number < setting.minimum:
            return f"{setting.name}: must be at least {setting.minimum}"
        if setting.maximum is not None and number > setting.maximum:
            return f"{setting.name}: must be at most {setting.maximum}"
        return None
    if setting.kind == SIZE:
        if not SIZE_RE.match(value):
            return f"{setting.name}: expected WIDTH x HEIGHT, for example 800 x 600"
        return None
    if setting.kind == COLOR:
        parts = value.split()
        if len(parts) != max(setting.colors, 1):
            return (
                f"{setting.name}: expected {setting.colors} colours, "
                f"got {len(parts)}"
            )
        pattern = ALPHA_COLOR_RE if setting.alpha else COLOR_RE
        for part in parts:
            if not pattern.match(part):
                return f"{setting.name}: {part} is not a colour like #1e1e2e"
        return None
    if setting.kind == MODIFIER:
        if value.lower() == "none":
            return None
        if not MODIFIER_RE.match(value):
            return f"{setting.name}: expected a modifier such as Mod4 or none"
        return None
    if setting.kind == CRITERIA:
        # A criteria directive is criteria plus, usually, a command:
        # for_window [class="X"] floating enable
        if not value.startswith("["):
            return f'{setting.name}: expected criteria in brackets, for example [class="Firefox"]'
        if "]" not in value:
            return f"{setting.name}: the criteria are not closed with ]"
        return None
    if setting.kind == GRADIENT:
        # dunst takes a colour, or a gradient: "#000000", "#000 40% #fff".
        parts = [part for part in value.split() if not part.endswith("%")]
        if not parts or len(parts) > 2:
            return f"{setting.name}: expected one colour, or two for a gradient"
        pattern = ALPHA_COLOR_RE if setting.alpha else COLOR_RE
        for part in parts:
            if not pattern.match(part):
                return f"{setting.name}: {part} is not a colour like #1e1e2e"
        return None
    if setting.kind == TIME:
        # dunst parses a time with strtol: whole seconds, and -1 where the
        # setting allows it (show_age_threshold uses it for "never").
        if not INT_RE.match(value):
            return f"{setting.name}: expected a whole number of seconds"
        if int(value) < -1:
            return f"{setting.name}: -1 is the smallest value it takes"
        return None
    if setting.kind == LENGTH:
        # dunst takes a single number, or two between brackets: 300 or (0, 300).
        if INT_RE.match(value) or LENGTH_RE.match(value):
            return None
        if setting.pattern and re.match(setting.pattern, value):
            return None
        return f"{setting.name}: expected a number or (min, max), for example (0, 300)"
    if setting.pattern and not re.match(setting.pattern, value):
        return f"{setting.name}: {setting.help or 'that is not the expected form'}"
    if setting.kind == PATH:
        if not value:
            return f"{setting.name}: expected a path"
        return None
    if setting.kind == COMMAND:
        if not value:
            return f"{setting.name}: expected a command"
        return None
    return None


def normalise(setting: Setting, text: str) -> str:
    """Turn a value into the form written to the file."""
    value = text.strip()
    if setting.kind == BOOL:
        low = value.lower()
        if low in TRUTHY:
            return "yes"
        if low in FALSY:
            return "no"
    return value


def args(setting: Setting, value: str) -> str:
    """The argument text written after the directive name."""
    v = normalise(setting, value)
    if setting.kind == INT and setting.unit:
        v = f"{v}{setting.unit}"
    if setting.subkey:
        return f"{setting.subkey} {v}"
    return v


def render(setting: Setting, value: str) -> str:
    """The directive line (without the trailing newline) for a value."""
    value = normalise(setting, value)
    if setting.kind == INT and setting.unit:
        return f"{setting.name} {value}{setting.unit}"
    return f"{setting.name} {value}".strip()
