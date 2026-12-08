"""The parts every file-backed adapter does the same way.

Four tools, one shape: read a config, turn keys into edits, run the tool's own
gate, write through the shared writer, ask the tool to reload, then read the
file back. Only how a key becomes an edit, and what the gate can prove, differ
per tool, so those are the only methods a subclass has to write.

The read-back in ``verify`` is not the same claim as "the tool accepted it", and
it is worth saying why. None of these tools reports the config it is running: i3
has no query for a setting, polybar and dunst have no validator, and picom only
says whether it started. So verify makes two narrower claims: the file now reads
the planned value through the same reader the editor uses, which catches a
drop-in that shadows the key, a section written into the wrong file, and a value
the tool would read as something else; and the tool is still running after being
asked to reload. ``notes()`` states what is left over.
"""

from __future__ import annotations

from pathlib import Path

from ...config import reload as reloading
from ...config.backup import Guard
from .. import files
from ..adapter import AdapterBase, Availability, Plan, PresetError, Row, Written


YES = {"yes", "true", "on"}
NO = {"no", "false", "off"}


def same(before: str | None, after: str | None) -> bool:
    """Whether two written values say the same thing.

    Whitespace, and the quotes a tool allows around a value, are not part of the
    value, so they are normalised first. Everything else is compared as written:
    ``#1e1e2e`` and ``#1E1E2E`` are different bytes in the file, and the file is
    what these four tools read.
    """
    if before is None or after is None:
        return before is after
    left = " ".join(before.split())
    right = " ".join(after.split())
    for quote in ('"', "'"):
        if len(left) >= 2 and left[0] == left[-1] == quote:
            left = left[1:-1].strip()
        if len(right) >= 2 and right[0] == right[-1] == quote:
            right = right[1:-1].strip()
    if left == right:
        return True
    # picom takes true/false, polybar takes yes/no, and both read either: the
    # same truth value in the tool's own spelling is not a change to make.
    return left.lower() in YES and right.lower() in YES or left.lower() in NO and right.lower() in NO


class FileAdapter(AdapterBase):
    """An adapter for a tool this app edits by writing its config files."""

    def __init__(self, session, guard: Guard | None = None) -> None:
        self.session = session
        self.guard = guard if guard is not None else getattr(session, "guard", None)
        self._was_running: bool | None = None

    # -- availability -----------------------------------------------------
    def running(self) -> bool | None:
        """Whether the tool is running now, or None when that is not knowable."""
        return None

    def available(self) -> Availability:
        if self.session is None:
            return Availability(
                installed=False,
                config=False,
                reason=f"there is no {self.id} config on this machine to change",
            )
        primary = getattr(self.session, "primary", None)
        if primary is None:
            return Availability(config=False, reason=f"{self.id} has no config file to change")
        if not Path(primary).exists():
            return Availability(config=False, reason=f"{primary} is not there")
        return Availability(installed=True, config=True, running=self.running())

    # -- checks -----------------------------------------------------------
    def validate(self, plan: Plan) -> None:
        """Every candidate through the tool's own gate, each result kept."""
        for edit in plan.edits:
            if not edit.changed:
                continue
            result = self.session.validate_edit(edit)
            plan.validations.append(result)
            if not result.ok:
                raise PresetError(f"{edit.path.name}: {result.message}")

    def read(self, row: Row) -> str | None:  # pragma: no cover - one per tool
        """What the file reads for this row, read back after a write."""
        raise NotImplementedError

    def verify(self, plan: Plan) -> None:
        self.session.load()
        for row in plan.rows:
            now = self.read(row)
            if same(now, row.new):
                continue
            if now is None:
                raise PresetError(f"{row.key} is not in the file after the write")
            raise PresetError(f"{row.key} reads {now!r} after the write, not {row.new!r}")
        if self._was_running and not self.running():
            raise PresetError(f"{self.id} is not running after the reload")

    # -- writing ----------------------------------------------------------
    def write(self, plan: Plan) -> Written:
        if self.guard is None:
            raise PresetError(f"{self.id} has no backup guard, so nothing may be written")
        written = files.write(plan, self.guard)
        self.session.load()
        return written

    def restore(self, written: Written) -> None:
        files.restore(written, self.guard)
        self.session.load()

    def reload(self) -> None:
        """Ask the tool to read its config again, if it is running at all.

        A tool that is not running has nothing to reload: it reads the file when
        it starts. Remembering that here is what lets ``verify`` ask the right
        question afterwards instead of failing a machine where dunst is simply
        not started yet.
        """
        self._was_running = bool(self.running())
        if not self._was_running:
            return
        reloading.reload_tool(self.id)
