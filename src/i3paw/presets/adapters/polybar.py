"""polybar: the bar's own keys and the options of every module it shows.

A preset addresses a bar key by section (``[bar/main]``) and a module by its own
section (``[module/cpu]``), because polybar keeps them apart and so does the
file. Both kinds are planned together, one edit per file, so a look that sets
the bar's colours and a module's labels writes each file once.

polybar has no config validator at all, so this adapter's check is the session's
own reader: the file has to parse the way polybar's ini reader parses it, with
the keys, colours, fonts and module names polybar knows. ``notes()`` says the
rest.
"""

from __future__ import annotations

from typing import Sequence

from ..adapter import Change, Font, Plan, PresetError, Row
from ...schema import polybar as schema
from .base import FileAdapter


def _sections(changes: Sequence[Change], bars: list[str]) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    """Split changes into (bar name -> keys, module name -> options)."""
    bar_keys: dict[str, dict[str, str]] = {}
    module_keys: dict[str, dict[str, str]] = {}
    for change in changes:
        section = change.section or ""
        if section.startswith("module/"):
            module_keys.setdefault(section[len("module/"):], {})[change.key] = change.value
            continue
        if section.startswith("bar/"):
            name = section[len("bar/"):]
        elif section:
            raise PresetError(
                f"{change.where()}: a polybar section is [bar/<name>] or [module/<name>]"
            )
        elif bars:
            name = bars[0][len("bar/"):] if bars[0].startswith("bar/") else bars[0]
        else:
            raise PresetError(f"{change.where()}: this config has no bar to put {change.key} in")
        bar_keys.setdefault(name, {})[change.key] = change.value
    return bar_keys, module_keys


class PolybarAdapter(FileAdapter):
    id = "polybar"
    label = "polybar"
    components = ("polybar",)

    def running(self) -> bool:
        return self.session.running()

    def component_for(self, change: Change) -> str:
        return "polybar"

    def plan(self, changes: Sequence[Change]) -> Plan:
        plan = Plan(adapter=self.id)
        bar_keys, module_keys = _sections(changes, self.session.bars())
        for name, options in bar_keys.items():
            section = f"bar/{name}"
            for key, value in options.items():
                plan.rows.append(
                    Row("polybar", key, self.session.raw(section, key), value, section=section)
                )
        for name, options in module_keys.items():
            section = f"module/{name}"
            for key, value in options.items():
                plan.rows.append(
                    Row("polybar", key, self.session.raw(section, key), value, section=section)
                )
        try:
            plan.edits = self.session.plan_mixed(bars=bar_keys, modules=module_keys)
        except (KeyError, ValueError) as error:
            raise PresetError(f"polybar: {error}") from error
        return plan

    def read(self, row: Row) -> str | None:
        return self.session.raw(row.section or "", row.key)

    def font_change(self, font: Font) -> Change | None:
        """One of the bar's ``font-N`` slots, with the family kept if not installed."""
        target = font.target.split(".", 1)[1] if "." in font.target else font.target
        # "polybar.bar" is the bar's first font: the slot a look changes when it
        # says "the bar's font". font-1 and up are left as they are.
        if target == "bar":
            target = "font-0"
        if not target.startswith("font-"):
            raise PresetError(
                f"polybar has no font slot called {target}; it has bar (its first font)"
            )
        bars = self.session.bars()
        if not bars:
            return None
        section = bars[0] if bars[0].startswith("bar/") else f"bar/{bars[0]}"
        current = self.session.raw(section, target)
        if current is None:
            return None
        family, descriptors, offset = schema.font_parts(current)
        family = font.family or family
        if not family:
            return None
        size = schema.font_size(descriptors)
        if font.size is not None:
            size = str(font.size)
        descriptors = schema.font_set_size(descriptors, size)
        if font.weight:
            kept = [part for part in descriptors.split(":") if part and not part.startswith("weight=")]
            kept.append(f"weight={font.weight}")
            descriptors = ":".join(kept)
        value = schema.font_value(family, descriptors, offset)
        if not value:
            return None
        return Change("polybar", target, value, section=section, line=font.line)

    def notes(self) -> tuple[str, ...]:
        return (
            "polybar has no config validator: the check reads the candidate the way polybar's "
            "own ini reader does (keys, colours, fonts, module names), so a key polybar would "
            "silently ignore is caught but a value it would reject at draw time is not.",
            "the restart is checked by the bar still running afterwards; what the bar draws is "
            "not checked at all.",
        )
