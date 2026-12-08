"""i3: the frame, its colours, and the fonts i3 draws with.

Everything a look sets on the window manager lands here: the directives the i3
schema knows, the seven client colour classes, the eleven i3bar colour states,
and both fonts. A preset addresses a key inside the bar block with a ``bar.``
prefix (``bar.height``), because ``font`` at the top level is the frame's font
and ``font`` inside ``bar { }`` is the bar's, and one word cannot mean both.
"""

from __future__ import annotations

from typing import Sequence

from ...schema import bar as bar_schema
from ...schema import i3 as schema
from ...schema.model import COLOR, STRING, Setting, validate
from ...tools import i3 as i3tool
from ..adapter import Change, Font, Plan, PresetError, Row, Skip
from .base import FileAdapter

# The colours, by the name i3 gives them: "client.focused" for a window class,
# "focused_workspace" for a bar state. Each is one directive whose value is the
# class's whole field list.
CLIENT_COLOURS = {name: (label, fields) for name, label, fields in schema.CLIENT_COLOURS}
BAR_COLOURS = {name: (label, fields) for name, label, fields in schema.BAR_COLOURS}

BY_KEY = {i3tool.setting_key(setting): setting for setting in schema.ALL}
BY_NAME = {setting.name: setting for setting in schema.ALL}
BAR_BY_NAME = {setting.name: setting for setting in bar_schema.ALL}

FRAME_FONT = "title"
BAR_FONT = "bar"

#: The key each slot writes. The frame's font is the top-level ``font``
#: directive; the bar's is the ``font`` inside ``bar { }``.
SLOT_KEYS = {FRAME_FONT: "font", BAR_FONT: "bar.font"}

STYLE_WORDS = ("bold", "italic", "oblique", "semibold", "light", "medium", "normal")


def colour_setting(name: str) -> Setting | None:
    """The Setting for one colour class, or None if i3 has no such class."""
    if name in CLIENT_COLOURS:
        label, fields = CLIENT_COLOURS[name]
        return Setting(name, label, "Colours", COLOR, colors=len(fields))
    if name in BAR_COLOURS:
        label, fields = BAR_COLOURS[name]
        return Setting(name, label, "Colours", COLOR, block=("bar", "colors"),
                       colors=len(fields))
    return None


def setting_for(key: str) -> Setting | None:
    """The Setting a preset key names, in the order the config would read it."""
    colour = colour_setting(key)
    if colour is not None:
        return colour
    if key.startswith("bar."):
        return BAR_BY_NAME.get(key[len("bar."):])
    return BY_KEY.get(key) or BY_NAME.get(key)


def pango_parts(value: str) -> tuple[str, str, str, str]:
    """Split an i3 font into (prefix, family, style, size).

    i3 writes fonts as a Pango description: an optional ``pango:`` prefix, the
    family, an optional style word, and the size last. A family can hold spaces,
    so the split works from the end.
    """
    text = value.strip()
    prefix = ""
    if text.startswith("pango:"):
        prefix, text = "pango:", text[len("pango:"):]
    tokens = text.split()
    size = ""
    if tokens and tokens[-1].isdigit():
        size = tokens.pop()
    style = ""
    if tokens and tokens[-1].lower() in STYLE_WORDS:
        style = tokens.pop()
    return prefix, " ".join(tokens), style, size


def pango_value(prefix: str, family: str, style: str, size: str) -> str:
    bits = [f"{prefix}{family}".strip()]
    if style:
        bits.append(style)
    if size:
        bits.append(size)
    return " ".join(bits)


class I3Adapter(FileAdapter):
    id = "i3"
    label = "i3"
    components = ("i3",)

    def running(self) -> bool:
        return i3tool.running()

    def component_for(self, change: Change) -> str:
        return "i3"

    def plan(self, changes: Sequence[Change]) -> Plan:
        plan = Plan(adapter=self.id)
        items: list[tuple[Setting, str]] = []
        for change in changes:
            if change.section:
                raise PresetError(
                    f"{change.where()}: i3 has no [{change.section}] section to write this in; "
                    "a key inside the bar block is spelled bar.<key>"
                )
            setting = setting_for(change.key)
            if setting is None:
                raise PresetError(f"{change.where()}: i3 does not read {change.key}")
            if setting.block and not self._has_block(setting.block[0]):
                # A key that only lives inside a block cannot be set in a config
                # that has no such block: writing it at the top level is a
                # different directive, and inventing the block is a change the
                # look did not ask for.
                plan.skipped.append(
                    Skip(
                        change,
                        f"this config has no {setting.block[0]} block to write this in",
                        "i3",
                    )
                )
                continue
            if setting.block == ("bar", "colors") and not self._has_bar_colours():
                # i3 only reads a bar colour inside a colors { } section, and
                # writing one anywhere else is a config i3 refuses to parse.
                plan.skipped.append(
                    Skip(change, "the bar block has no colors section to write this in", "i3")
                )
                continue
            problem = validate(setting, change.value)
            if problem:
                raise PresetError(f"{change.where()}: {problem}")
            items.append((setting, change.value))
            plan.rows.append(
                Row("i3", change.key, self.session.value(setting), change.value,
                    self._note(setting), section=change.key)
            )
        plan.edits = self.session.plan_mixed(settings=items)
        return plan

    def _has_block(self, name: str) -> bool:
        """Whether any document in this config opens that block."""
        for doc in self.session.docs.values():
            for entry in doc.entries():
                if entry.block and entry.block[0] == name:
                    return True
        return False

    def _has_bar_colours(self) -> bool:
        """Whether any bar block in this config has a colors { } section."""
        for doc in self.session.docs.values():
            for entry in doc.entries():
                if tuple(entry.block)[:2] == ("bar", "colors"):
                    return True
        return False

    @staticmethod
    def _note(setting: Setting) -> str:
        if setting.name in CLIENT_COLOURS:
            fields = CLIENT_COLOURS[setting.name][1]
            return "the class's fields: " + " ".join(fields)
        if setting.name in BAR_COLOURS:
            fields = BAR_COLOURS[setting.name][1]
            return "the bar state's fields: " + " ".join(fields)
        if setting.block:
            return "inside the bar block"
        return ""

    def read(self, row: Row) -> str | None:
        setting = setting_for(row.key)
        if setting is None:
            return None
        return self.session.value(setting)

    def font_change(self, font: Font) -> Change | None:
        target = font.target.split(".", 1)[1] if "." in font.target else font.target
        if target not in SLOT_KEYS:
            raise PresetError(
                f"i3 has no font slot called {target}; it has {FRAME_FONT} and {BAR_FONT}"
            )
        key = SLOT_KEYS[target]
        setting = setting_for(key)
        assert setting is not None
        current = self.session.value(setting)
        if current is None:
            return None
        prefix, family, style, size = pango_parts(current)
        family = font.family or family
        if not family:
            return None
        if font.size is not None:
            size = str(font.size)
        if font.weight:
            style = font.weight
        return Change("i3", key, pango_value(prefix, family, style, size), line=font.line)

    def notes(self) -> tuple[str, ...]:
        return (
            "i3 -C parses the candidate with i3's own parser, and that is all it proves: "
            "a value i3 reads but dislikes (a bar colour on a class that takes five fields) "
            "still passes if it parses.",
            "i3 has no query for the config it is running, so the value is read back from "
            "the file and i3 is checked for still answering on its socket.",
        )
