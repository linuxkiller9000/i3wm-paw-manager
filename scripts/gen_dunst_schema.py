"""Generate the dunst table from dunst's own settings table.

Run it when the version changes, not at install time:

    python3 scripts/gen_dunst_schema.py --dunst /path/to/dunst

The output is committed, so the app never needs dunst's sources at runtime, and
the diff of this file is reviewable line by line. The source of truth is
``src/settings_data.h``: it is the table dunst itself validates a config
against, so a key that is not in it is a key dunst ignores. The descriptions in
that table are dunst's own, which is why they are the help text here rather than
my paraphrase.

What the table does not say, and this script adds by hand: which value shape a
type is (dunst's TYPE_CUSTOM is "run this parser", so the parser's value list is
matched to the setting by name below), and the handful of keys whose name does
not tell you what they hold.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# dunst's type -> the kind the app edits. The ones marked "by hand" are matched
# to a value list below, because the C table only names a parser function.
KINDS = {
    "TYPE_INT": "INT",
    "TYPE_ID": "INT",
    "TYPE_DOUBLE": "FLOAT",
    "TYPE_STRING": "STRING",
    "TYPE_COLOR": "COLOR",
    "TYPE_PATH": "PATH",
    "TYPE_LIST": "STRING",
    "TYPE_GRADIENT": "GRADIENT",
    # seconds, or the word "never" for a notification that does not time out
    "TYPE_TIME": "TIME",
    # a number, or a (min, max) pair: 300, or (0, 300)
    "TYPE_LENGTH": "LENGTH",
}

# The value lists in settings_data.h, by setting name. dunst keeps these in
# separate arrays and points each setting at one with a parser function, so the
# link is by name here and a test asserts every one of them is used.
ENUMS = {
    "sort": "sort_type_enum_data",
    "follow": "follow_mode_enum_data",
    "separator_color": "sep_color_enum_data",
    "origin": "origin_enum_data",
    "corners": "corners_enum_data",
    "progress_bar_corners": "corners_enum_data",
    "icon_corners": "corners_enum_data",
    "vertical_alignment": "vertical_alignment_enum_data",
    "progress_bar_horizontal_alignment": "horizontal_alignment_enum_data",
    "layer": "layer_enum_data",
    # rule fields: the manual documents these as global options, but dunst's own
    # table accepts them in a rule section only, and the table is what dunst
    # checks a config against.
    "markup": "markup_mode_enum_data",
    "ellipsize": "ellipsize_enum_data",
    "alignment": "horizontal_alignment_enum_data",
    "icon_position": "icon_position_enum_data",
    "fullscreen": "fullscreen_enum_data",
    "msg_urgency": "urgency_enum_data",
    "urgency": "urgency_enum_data",
}

# dunst's value list for sort also carries every spelling of true and false, which
# would make a combo of 22 entries for four real choices.
VALUES_OVERRIDE = {
    "sort": ("true", "false", "id", "urgency_ascending", "urgency_descending", "update"),
}

# Values that are accepted in more than the documented shape. dunst reads the
# old NxN offset form and logs a note asking for (N, N), so both are allowed
# here rather than the app refusing a line dunst still honours.
PATTERNS = {
    "offset": r"^\d+x\d+$",
}

# dunst's custom-typed settings that are not a value list and not a switch:
# monitor is a monitor number or a monitor name, so it stays text.
CUSTOM_STRINGS = {"monitor"}

# Where a name or a type would give the wrong editor, and why.
NOTES = {
    "format": "Pango markup with %s for the summary and %b for the body.",
    "offset": "Horizontal and vertical distance from the origin, as (x, y). "
    "The old NxN form is still read, and dunst logs a note when it is used.",
    "width": "A number, or a (min, max) pair the notification expands within.",
    "height": "A number, or a (min, max) pair; older dunst takes one number.",
    "font": "A Pango font description, such as Monospace 8.",
    "icon_path": "Directories separated by colons, searched in order.",
    "icon_theme": "Theme names separated by commas, the first that matches wins.",
    "dmenu": "The command dunst runs for the context menu.",
    "browser": "The command dunst runs to open a URL.",
    "timeout": "Seconds before the notification closes, or 0 for never.",
    "monitor": "A monitor number from 0, or a monitor name.",
    "geometry": "Removed: dunst splits it into width, height, origin, offset and "
    "notification_limit, and ignores this line.",
    "default_pause_level": "Notifications show only when their pause level is above this.",
    "override_pause_level": "The pause level a notification is given when it has none.",
    "sort": "true and false keep the old order; the other values choose by id, "
    "urgency or most recent update.",
    "idle_threshold": "Seconds of no keyboard or mouse before a notification counts "
    "as idle, or 0 to always count as idle.",
    "show_age_threshold": "Seconds before the notification shows its age, or -1 to never.",
    "transparency": "0 is opaque and 100 is invisible; X11 only.",
    "scale": "0 lets dunst pick; anything else is a fixed scale factor.",
    "line_height": "0 uses the font's own line height.",
    "gap_size": "Space between stacked notifications, in pixels.",
    "frame_width": "Border width in pixels, 0 for no border.",
    "background": "A colour, or two colours with an optional percentage between them "
    "for a gradient.",
    "highlight": "The colour of URLs and actions in the text: one colour, or a gradient.",
    "sort": "true and false keep the order notifications arrived in; id, "
    "urgency_ascending, urgency_descending and update sort them.",
    "mouse_left_click": "Actions separated by commas, run in order.",
    "mouse_middle_click": "Actions separated by commas, run in order.",
    "mouse_right_click": "Actions separated by commas, run in order.",
    "close": "A keyboard shortcut, such as ctrl+space.",
    "close_all": "A keyboard shortcut, such as ctrl+shift+space.",
    "history": "A keyboard shortcut, such as ctrl+grave.",
    "context": "A keyboard shortcut, such as ctrl+shift+period.",
}

# Keys the manual documents as gone. They are listed so a config that still has
# them says so instead of looking like a typo.
DEPRECATED = {}

# Keys the manual documents as removed, with what replaced them. dunst's table
# has no entry for them, so a config that still sets one gets "this key was
# removed" rather than "this key is a typo".
REMOVED = {
    "geometry": "Removed: split into width, height, origin, offset and "
    "notification_limit.",
    "markup": "No longer a global setting; dunst always reads markup, and a rule "
    "can strip it with markup = strip.",
    "alignment": "No longer a global setting; alignment is set per rule.",
    "icon_position": "No longer a global setting; icon_position is set per rule.",
    "word_wrap": "No longer a global setting; word_wrap is set per rule.",
}

# Which settings a rule can also set is not a question for the section column:
# dunst's table marks a setting as usable in a rule with ``rule_offset``, and
# format, min_icon_size and max_icon_size are listed as global while carrying
# one. Reading the section alone loses them, so the offset decides.

HEADER = '''"""dunst's own settings: the keys it reads, and what it does with them.

Generated by scripts/gen_dunst_schema.py from dunst {version}, out of
``src/settings_data.h``: the table dunst validates a config against. A key that
is not in here is a key dunst ignores, which is the difference between a page
that offers what dunst reads and one that offers what the name suggests.

* TYPE_TIME is seconds, and 0 means never for a timeout.
* TYPE_LENGTH is a number or a (min, max) pair, so it stays text with a shape
  rather than an integer.
* dunst's TYPE_CUSTOM means "run this parser"; the value lists are matched to
  the setting by name in the generator, and every one of them is used.
* urgency sections take only six keys each, and they are the same six.
"""

from __future__ import annotations

from dataclasses import dataclass

from .model import (
    BOOL,
    COLOR,
    ENUM,
    FLOAT,
    GRADIENT,
    INT,
    LENGTH,
    PATH,
    STRING,
    TIME,
    Setting,
)

VERSION = {version!r}


@dataclass(frozen=True)
class Section:
    name: str  # the ini section, without brackets
    blurb: str
    settings: tuple[Setting, ...]

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(setting.name for setting in self.settings)


def _s(name: str, label: str, kind: str, section: str, **kw) -> Setting:
    return Setting(name, label, section, kind, block=("dunst",), doc=name, **kw)

'''


def entries(header_text: str) -> list[dict[str, str | None]]:
    """Every setting in dunst's table, in the order dunst lists them.

    ``rule`` is the member of ``struct rule`` the setting fills, or None for a
    setting a rule cannot touch. It is read from the block that follows the
    entry's name, which is where dunst puts it.
    """
    pattern = re.compile(
        r"\{\s*\.name = \"([^\"]*)\",\s*\.section = \"([^\"]*)\",\s*"
        r"\.description = \"((?:[^\"\\]|\\.)*)\",\s*\.type = (TYPE_[A-Z_]+),\s*"
        # a default can be a quoted string with a comma in it: "(10, 50)"
        r"\.default_value = (\"(?:[^\"\\]|\\.)*\"|[^,]*),",
        re.S,
    )
    blocks = list(pattern.finditer(header_text))
    out = []
    for index, match in enumerate(blocks):
        name, section, description, kind, default = match.groups()
        stop = blocks[index + 1].start() if index + 1 < len(blocks) else len(header_text)
        member = re.search(
            r"rule_offset = offsetof\(struct rule, (\w+)\)",
            header_text[match.start():stop],
        )
        out.append(
            {
                "name": name,
                "section": section,
                "description": description.replace('\\"', '"').replace("\\n", " "),
                "type": kind,
                "default": default.strip(),
                "rule": member.group(1) if member else None,
            }
        )
    return out


def enums(header_text: str) -> dict[str, list[str]]:
    out = {}
    for match in re.finditer(r"string_to_enum_def (\w+)\[\]\s*=\s*\{(.*?)\n\};", header_text, re.S):
        out[match.group(1)] = re.findall(r"\{\s*\"([^\"]*)\"", match.group(2))
    return out


def rule_split(dunst: Path) -> tuple[set[str], set[str]]:
    """Which rule fields are filters and which change the notification.

    dunst's struct rule groups them under two comments, and rules.c relies on
    that layout, so it is the list to trust: the manual documents fewer fields
    than the table has.
    """
    text = (dunst / "src" / "rules.h").read_text(encoding="utf-8")
    start = text.find("struct rule {")
    end = text.find("};", start)
    if start < 0 or end < 0:
        raise SystemExit("rules.h: no struct rule to read the field groups from")
    filters: set[str] = set()
    modifying: set[str] = set()
    where = None
    for line in text[start:end].splitlines():
        if "/* filters */" in line:
            where = filters
            continue
        if "/* modifying */" in line:
            where = modifying
            continue
        if where is None or ";" not in line:
            continue
        code = line.split("//")[0].strip()
        name = code.split(";")[0].split()[-1].lstrip("*")
        if name and name.isidentifier():
            where.add(name)
    return filters, modifying


def version(dunst: Path) -> str:
    changelog = dunst / "CHANGELOG.md"
    if changelog.is_file():
        for line in changelog.read_text(encoding="utf-8").splitlines():
            match = re.match(r"## (\S+)", line)
            if match:
                return match.group(1)
    return "unknown"


def clean_default(value: str) -> str | None:
    text = value.strip()
    if text in ("NULL", '""'):
        return None
    if text.startswith('"') and text.endswith('"'):
        return text[1:-1]
    return text


def label(name: str) -> str:
    words = name.replace("_", " ")
    return words[0].upper() + words[1:]


def emit(dunst: Path) -> str:
    header = (dunst / "src" / "settings_data.h").read_text(encoding="utf-8")
    found = entries(header)
    values = enums(header)
    filters, modifying = rule_split(dunst)
    out = [HEADER.format(version=version(dunst))]
    used_enums: set[str] = set()

    groups: dict[str, list[dict[str, str]]] = {
        "global": [],
        "experimental": [],
        "urgency": [],
        "rules": [],
    }
    for entry in found:
        section = entry["section"]
        key = "rules" if section == "*" else section
        if key.startswith("urgency_"):
            key = "urgency"
        if entry["name"] not in [e["name"] for e in groups[key]]:
            groups[key].append(entry)
        # A setting with a rule offset belongs in the rule list as well, whatever
        # section its own entry names.
        if entry["rule"] and entry["name"] not in [e["name"] for e in groups["rules"]]:
            groups["rules"].append(entry)

    for key, constant in (
        ("global", "GLOBAL"),
        ("urgency", "URGENCY"),
        ("experimental", "EXPERIMENTAL"),
        ("rules", "RULES"),
    ):
        out.append(f"\n{constant}: tuple[Setting, ...] = (\n")
        for entry in groups[key]:
            name = entry["name"]
            kind = KINDS.get(entry["type"])
            extra = ""
            if kind is None and entry["type"] == "TYPE_CUSTOM":
                # dunst's custom type is "run this parser". The ones that take a
                # value list are matched by name; the rest are the true/false
                # switches, which dunst parses with its boolean parser.
                # "*" is how a rule field spells "match anything", which is a
                # switch in the same way true and false are.
                if name not in ENUMS and clean_default(entry["default"]) in ("true", "false", "*"):
                    kind = "BOOL"
                elif name in CUSTOM_STRINGS:
                    kind = "STRING"
            if name in ENUMS:
                used_enums.add(ENUMS[name])
                kind = "ENUM"
                chosen = VALUES_OVERRIDE.get(name, values[ENUMS[name]])
                listed = ", ".join(repr(value) for value in chosen)
                extra = f", values=({listed})"
            if kind is None:
                raise SystemExit(f"{name}: dunst's type {entry['type']} has no kind in this script")
            default = clean_default(entry["default"])
            if default is not None:
                extra += f", default={default!r}"
            if name in NOTES:
                extra += f", note={NOTES[name]!r}"
            if name in PATTERNS:
                extra += f", pattern={PATTERNS[name]!r}"
            if name in DEPRECATED:
                extra += f", deprecated=True, reason={DEPRECATED[name]!r}"
            out.append(
                f"    _s({name!r}, {label(name)!r}, {kind}, {key!r}{extra}),\n"
            )
        out.append(")\n")

    match_fields: list[str] = []
    set_fields: list[str] = []
    for entry in groups["rules"]:
        name = entry["name"]
        member = entry["rule"] or name
        if member in filters:
            match_fields.append(name)
        elif member in modifying:
            set_fields.append(name)
        else:
            raise SystemExit(
                f"rule field {name!r} fills {member!r}, which is in neither half of "
                "struct rule; the split is wrong"
            )
    out.append("\n# What a rule can match on, and what it can change.\n")
    for constant, names in (("MATCH_FIELDS", match_fields), ("SET_FIELDS", set_fields)):
        listed = ", ".join(repr(name) for name in names) + ("," if len(names) == 1 else "")
        out.append(f"{constant}: tuple[str, ...] = ({listed})\n")

    missing = (filters | modifying) - {entry["rule"] for entry in groups["rules"]}
    if missing:
        raise SystemExit(
            f"struct rule members with no setting in dunst's table: {sorted(missing)}"
        )

    unused = set(ENUMS.values()) - used_enums
    if unused:
        raise SystemExit(f"value lists in ENUMS that no setting used: {sorted(unused)}")

    tail = '''

SECTIONS: tuple[Section, ...] = (
    Section(
        "global",
        "Everything about the notification window, what it shows and how it behaves.",
        GLOBAL,
    ),
    Section(
        "urgency_low",
        "What a low-urgency notification looks like. dunst reads the same six keys "
        "in each urgency section.",
        URGENCY,
    ),
    Section(
        "experimental",
        "Settings dunst marks experimental, which may change between releases.",
        EXPERIMENTAL,
    ),
)
URGENCY_SECTIONS = ("urgency_low", "urgency_normal", "urgency_critical")

# Keys an older config may still set, which this dunst does not read at all.
REMOVED_KEYS: dict[str, str] = {removed}


def removed(key: str) -> str | None:
    """Why a key that used to exist is not read any more, or None."""
    return REMOVED_KEYS.get(key)


def is_match(key: str) -> bool:
    """Whether a rule field filters notifications rather than changing them."""
    return key in MATCH_FIELDS


def rule_field(key: str) -> Setting | None:
    """The setting for a key inside a rule section."""
    for setting in RULES:
        if setting.name == key:
            return setting
    return None


ALL: tuple[Setting, ...] = GLOBAL + EXPERIMENTAL
BY_KEY = {setting.name: setting for setting in ALL}


def section(name: str) -> Section | None:
    if name in URGENCY_SECTIONS:
        name = "urgency_low"
    for found in SECTIONS:
        if found.name == name:
            return found
    return None


def urgency_keys() -> tuple[str, ...]:
    return tuple(setting.name for setting in URGENCY)


def option(section_name: str, key: str) -> Setting | None:
    """The setting for a key in a section, or None when dunst does not read it there."""
    if section_name in URGENCY_SECTIONS:
        section_name = "urgency_low"
    found = section(section_name)
    if found is None:
        return None
    for setting in found.settings:
        if setting.name == key:
            return setting
    return None
'''
    out.append(tail.replace("{removed}", repr(REMOVED)))
    return "".join(out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dunst", required=True, help="a dunst source checkout")
    parser.add_argument("--out", default="src/i3paw/schema/dunst.py")
    args = parser.parse_args()
    dunst = Path(args.dunst)
    table = dunst / "src" / "settings_data.h"
    if not table.is_file():
        print(f"missing {table}", file=sys.stderr)
        return 2
    Path(args.out).write_text(emit(dunst), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
