"""picom: the compositor's options, one file, one section.

Every key a look sets on picom is an option in ``[options]``: shadows, blur,
opacity, corners, the backend. The session already knows how to write one
option, so this adapter is the mapping from a preset's keys to that call, plus
the honesty about the gate: picom has no dry run, so the check is picom itself
being started on the candidate and asked what it thinks.
"""

from __future__ import annotations

from typing import Sequence

from ...config import reload as reloading
from ...schema import picom as schema
from ..adapter import Change, Plan, PresetError, Row
from .base import FileAdapter


class PicomAdapter(FileAdapter):
    id = "picom"
    label = "picom"
    components = ("picom",)

    def running(self) -> bool:
        return reloading.available("picom")

    def component_for(self, change: Change) -> str:
        return "picom"

    def plan(self, changes: Sequence[Change]) -> Plan:
        plan = Plan(adapter=self.id)
        options: dict[str, str] = {}
        for change in changes:
            if change.section and change.section != "options":
                raise PresetError(
                    f"{change.where()}: picom keeps its options in [options], "
                    f"not in [{change.section}]"
                )
            setting = schema.BY_KEY.get(change.key)
            if setting is None:
                raise PresetError(f"{change.where()}: picom has no option called {change.key}")
            options[change.key] = change.value
            plan.rows.append(Row("picom", change.key, self.session.value(setting), change.value))
        try:
            edit = self.session.plan_options(options)
        except (KeyError, ValueError) as error:
            raise PresetError(f"picom: {error}") from error
        if edit is not None:
            plan.edits.append(edit)
        return plan

    def read(self, row: Row) -> str | None:
        setting = schema.BY_KEY.get(row.key)
        if setting is None:
            return None
        return self.session.value(setting)

    def notes(self) -> tuple[str, ...]:
        return (
            "picom has no dry run: the check starts picom on the candidate config and reads "
            "what it says, which is the only way to know the file loads.",
            "the options are read back from the file afterwards and picom is checked for still "
            "running; picom does not report the values it is using.",
        )
