"""dunst: the notification window, its sections, and the file that decides them.

dunst reads a base ``dunstrc`` and then every file in ``dunstrc.d`` in
alphabetical order, last value wins, so a key is written to the file that
decides it today rather than to the base file where a drop-in would shadow it.
The session already does that, and every row says which file it lands in.

dunst has no config validator either. The check is dunst's own reader: every
key has to be one dunst reads in the section it is written in, and the reload is
checked by dunst still running.
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from ...schema import dunst as schema
from ..adapter import Change, Font, Plan, PresetError, Row
from .base import FileAdapter

STYLE_WORDS = ("bold", "italic", "oblique", "semibold", "light", "medium", "normal")


def font_parts(value: str) -> tuple[str, str, str]:
    """Split a dunst font (``Family 11``, or ``Family bold 11``) into its parts."""
    tokens = value.strip().split()
    size = ""
    if tokens and tokens[-1].isdigit():
        size = tokens.pop()
    style = ""
    if tokens and tokens[-1].lower() in STYLE_WORDS:
        style = tokens.pop()
    return " ".join(tokens), style, size


def font_value(family: str, style: str, size: str) -> str:
    bits = [family.strip()]
    if style:
        bits.append(style)
    if size:
        bits.append(size)
    return " ".join(bit for bit in bits if bit)


class DunstAdapter(FileAdapter):
    id = "dunst"
    label = "dunst"
    components = ("dunst",)

    def running(self) -> bool:
        return self.session.running()

    def component_for(self, change: Change) -> str:
        return "dunst"

    def plan(self, changes: Sequence[Change]) -> Plan:
        plan = Plan(adapter=self.id)
        triples: list[tuple[str, str, str]] = []
        for change in changes:
            section = change.section or "global"
            triples.append((section, change.key, change.value))
            owner = self.session.owner(section, change.key) or self.session.primary
            note = f"written to {Path(owner).name}" if owner else ""
            plan.rows.append(
                Row("dunst", change.key, self.session.raw(section, change.key), change.value,
                    note, section=section)
            )
        try:
            plan.edits = self.session.plan_changes(triples)
        except (KeyError, ValueError) as error:
            raise PresetError(f"dunst: {error}") from error
        return plan

    def read(self, row: Row) -> str | None:
        return self.session.raw(row.section or "global", row.key)

    def font_change(self, font: Font) -> Change | None:
        target = font.target.split(".", 1)[1] if "." in font.target else font.target
        if target != "global":
            raise PresetError(f"dunst has no font slot called {target}; it has global")
        current = self.session.raw("global", "font")
        if current is None:
            return None
        family, style, size = font_parts(current)
        family = font.family or family
        if not family:
            return None
        if font.size is not None:
            size = str(font.size)
        if font.weight:
            style = font.weight
        return Change("dunst", "font", font_value(family, style, size), section="global",
                      line=font.line)

    def notes(self) -> tuple[str, ...]:
        return (
            "dunst has no config validator: the check reads the candidate the way dunst does "
            "(sections, keys, the drop-ins that decide a value), so a key dunst would ignore is "
            "caught and a value it would refuse at draw time is not.",
            "the reload is checked by dunst still running; whether a notification looks right "
            "is not checked.",
        )
