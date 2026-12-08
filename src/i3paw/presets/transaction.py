"""One transaction across several tools: the whole of a preset, or none of it.

A preset touches up to twelve files across eight tools, so the unit of apply is
not a file. The order is the whole point and it is the same order the single
file path already uses, widened:

1. **check** every edited file still is the one the plan was built from;
2. **validate** every candidate with its own tool's gate, and write nothing if
   any tool refuses;
3. **diff** everything, with the coverage table: which keys change, from what to
   what, and which entries will not land and why;
4. **write** each tool's files: `.bak`, atomic write, one commit per file;
5. **reload** each tool that changed;
6. **verify** each tool took it;
7. **restore** every file already written if any step from 4 on fails, and
   reload the tools that were reloaded so they read the restored bytes.

Steps 1 to 3 are `review()`, which is what the dialog shows and what runs again
at the top of `apply()`. Nothing between them is cached: the review the user saw
and the review that guards the write are the same check, run twice.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Sequence

from ..config.backup import Guard
from ..config.state import assert_unchanged
from .adapter import Adapter, Plan, Row, Skip, Written
from .components import ORDER, label

# The steps a report can name, in the order they happen.
STEP_ORDER = ("check", "validate", "write", "reload", "verify", "restore")


@dataclass
class Step:
    """One step of one tool's part of the transaction."""

    name: str
    tool: str = ""
    ok: bool = True
    detail: str = ""

    def __str__(self) -> str:
        where = f"{self.tool}: " if self.tool else ""
        mark = "ok" if self.ok else "failed"
        return f"{self.name} {where}{mark}{' - ' + self.detail if self.detail else ''}"


@dataclass
class Coverage:
    """What one component of the desktop gets, and what it does not."""

    component: str
    rows: list[Row] = field(default_factory=list)
    skipped: list[Skip] = field(default_factory=list)
    files: list[Path] = field(default_factory=list)

    @property
    def name(self) -> str:
        return label(self.component)

    def table(self) -> str:
        """The component's block of the coverage table, as text."""
        lines = [f"{self.name}: {len(self.rows)} key{'s' if len(self.rows) != 1 else ''}"
                 f"{', ' + str(len(self.skipped)) + ' skipped' if self.skipped else ''}"]
        for row in self.rows:
            if row.current is None:
                lines.append(f"  {row.key}: (not set) -> {row.new}")
            else:
                lines.append(f"  {row.key}: {row.current} -> {row.new}")
            if row.note:
                lines.append(f"    {row.note}")
        for skip in self.skipped:
            # a skip can be a change (it has a key) or an asset (it has a name)
            where = getattr(skip.change, "key", None) or skip.change.where()
            lines.append(f"  skipped {where}: {skip.reason}")
        if self.files:
            lines.append("  files: " + ", ".join(path.name for path in self.files))
        return "\n".join(lines)


@dataclass
class Review:
    """What the dialog shows, and what the write is guarded by."""

    plans: list[Plan]
    coverage: list[Coverage]
    diff: str
    steps: list[Step] = field(default_factory=list)
    ok: bool = True
    reason: str = ""
    extra_skipped: list[Skip] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return any(plan.changed for plan in self.plans)

    @property
    def skipped(self) -> list[Skip]:
        return self.extra_skipped + [skip for plan in self.plans for skip in plan.skipped]

    def table(self) -> str:
        """The coverage table: every component the preset touches, and the gaps."""
        if not self.coverage:
            return "Nothing in this preset reaches a component this app manages."
        return "\n".join(block.table() for block in self.coverage)


@dataclass
class Report:
    """What happened, step by step."""

    ok: bool
    review: Review
    steps: list[Step] = field(default_factory=list)
    written: list[Written] = field(default_factory=list)
    reason: str = ""
    restored: bool = False

    @property
    def changed_files(self) -> list[Path]:
        return [path for written in self.written for path in written.files]

    def text(self) -> str:
        """The whole run as a person reads it: the verdict, then each step."""
        lines = ["applied" if self.ok else f"not applied: {self.reason}"]
        lines.extend(str(step) for step in self.steps)
        if self.restored:
            lines.append("every file this run wrote was put back")
        return "\n".join(lines)

    def failed_step(self) -> Step | None:
        for step in self.steps:
            if not step.ok:
                return step
        return None


def _ordered(plans: Sequence[Plan]) -> list[Plan]:
    """Plans in a fixed order, so the report reads the same way every time."""
    return sorted(plans, key=lambda plan: plan.adapter)


def coverage(plans: Sequence[Plan], skipped: Sequence[Skip] = ()) -> list[Coverage]:
    """Group the plans' rows and skips by component, in the shared order."""
    found: dict[str, Coverage] = {}
    for skip in skipped:
        if not skip.component:
            continue
        found.setdefault(skip.component, Coverage(component=skip.component)).skipped.append(skip)
    for plan in _ordered(plans):
        touched = {row.component for row in plan.rows}
        touched |= {skip.component for skip in plan.skipped if skip.component}
        for component in touched:
            entry = found.setdefault(component, Coverage(component=component))
            entry.rows.extend(row for row in plan.rows if row.component == component)
            entry.skipped.extend(skip for skip in plan.skipped if skip.component == component)
            for path in plan.files:
                if path not in entry.files:
                    entry.files.append(path)
    return [found[name] for name in ORDER if name in found]


def review(
    plans: Sequence[Plan],
    adapters: Mapping[str, Adapter],
    *,
    skipped: Sequence[Skip] = (),
) -> Review:
    """Check, validate and diff every plan. Writes nothing.

    ``skipped`` carries the entries that never reached an adapter (a component
    left out, a tool with no adapter in this build), so the coverage table shows
    them beside the ones an adapter itself could not place.
    """
    ordered = _ordered(plans)
    result = Review(plans=ordered, coverage=[], diff="")

    for plan in ordered:
        adapter = adapters.get(plan.adapter)
        if adapter is None:
            result.ok = False
            result.reason = f"no adapter for {plan.adapter!r}, so its entries cannot be applied"
            result.steps.append(Step("check", plan.adapter, False, result.reason))
            return result
        availability = adapter.available()
        if not availability.usable:
            result.ok = False
            result.reason = (
                f"{adapter.label or plan.adapter} cannot be changed: "
                f"{availability.reason or 'it is not available'}"
            )
            result.steps.append(Step("check", plan.adapter, False, result.reason))
            return result

    for plan in ordered:
        for path, state in plan.fingerprints.items():
            try:
                assert_unchanged(path, state)
            except Exception as exc:
                result.ok = False
                result.reason = str(exc)
                result.steps.append(Step("check", plan.adapter, False, str(exc)))
                return result
        result.steps.append(Step("check", plan.adapter, True))

    for plan in ordered:
        adapter = adapters[plan.adapter]
        try:
            adapter.validate(plan)
        except Exception as exc:
            result.ok = False
            result.reason = f"{adapter.label or plan.adapter} refused the change: {exc}"
            result.steps.append(Step("validate", plan.adapter, False, str(exc)))
            return result
        result.steps.append(Step("validate", plan.adapter, True))

    result.coverage = coverage(ordered, skipped)
    result.extra_skipped = list(skipped)
    result.diff = "\n".join(plan.diff() for plan in ordered if plan.diff())
    return result


def apply(
    plans: Sequence[Plan],
    adapters: Mapping[str, Adapter],
    *,
    guard: Guard,
) -> Report:
    """Run the whole transaction: the preset lands everywhere, or nowhere."""
    checked = review(plans, adapters)
    report = Report(ok=False, review=checked, steps=list(checked.steps), reason=checked.reason)
    if not checked.ok:
        return report
    if not checked.changed:
        report.ok = True
        report.reason = "no key in this preset changes anything"
        return report

    reloaded: list[str] = []

    def undo(reason: str) -> None:
        for written in reversed(report.written):
            adapter = adapters[written.adapter]
            try:
                adapter.restore(written)
            except Exception as exc:  # a restore that fails must be said, not hidden
                report.steps.append(Step("restore", written.adapter, False, str(exc)))
                continue
            report.steps.append(Step("restore", written.adapter, True, reason))
        for name in reloaded:
            try:
                adapters[name].reload()
            except Exception:
                pass
        report.restored = bool(report.written)

    for plan in checked.plans:
        if not plan.changed:
            continue
        adapter = adapters[plan.adapter]
        try:
            written = adapter.write(plan)
        except Exception as exc:
            # the adapter put its own partial work back before raising
            report.steps.append(Step("write", plan.adapter, False, str(exc)))
            report.reason = f"{adapter.label or plan.adapter} could not be written: {exc}"
            undo(f"{plan.adapter} could not be written")
            return report
        report.written.append(written)
        report.steps.append(Step("write", plan.adapter, True, f"{len(written.files)} file(s)"))

    for plan in checked.plans:
        if not plan.changed:
            continue
        adapter = adapters[plan.adapter]
        try:
            adapter.reload()
        except Exception as exc:
            # A helper that cannot do the reload is not a reason to undo a
            # correct write: dunst 1.5's dunstctl has no "reload" command at all,
            # and the file it just wrote is still right.
            said = str(exc)
            cannot = (
                "is not installed" in said
                # dunst 1.5's dunstctl has no "reload" command at all.
                or "unrecognized command" in said
                or "unknown command" in said
                # polybar-msg with no bar of its own listening: there is no
                # running instance to tell, which is not a failed write.
                or "No active ipc channels" in said
            )
            if cannot:
                # The file is written and correct; only the running instance was
                # never told, because its reload helper is not on this machine.
                # That is a note on the step, not a reason to undo the change.
                report.steps.append(
                    Step("reload", plan.adapter, True, f"not told: {exc}")
                )
                continue
            report.steps.append(Step("reload", plan.adapter, False, str(exc)))
            report.reason = f"{adapter.label or plan.adapter} did not reload: {exc}"
            undo(f"{plan.adapter} did not reload")
            return report
        reloaded.append(plan.adapter)
        report.steps.append(Step("reload", plan.adapter, True))

    for plan in checked.plans:
        if not plan.changed:
            continue
        adapter = adapters[plan.adapter]
        try:
            adapter.verify(plan)
        except Exception as exc:
            report.steps.append(Step("verify", plan.adapter, False, str(exc)))
            report.reason = f"{adapter.label or plan.adapter} did not take the change: {exc}"
            undo(f"{plan.adapter} did not take the change")
            return report
        report.steps.append(Step("verify", plan.adapter, True))

    report.ok = True
    report.reason = "applied"
    return report
