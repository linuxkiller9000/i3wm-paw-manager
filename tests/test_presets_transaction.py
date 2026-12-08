"""The transaction: a preset lands everywhere, or nowhere.

Two tools, two files, and every failure point exercised: a file that moved, a
tool that refuses the candidate, a write that cannot finish, a reload that
fails, a verify that fails after both files are already written. In each case
the files on disk must be the ones the run started with, and the history must
say that it put them back.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.state import capture
from i3paw.presets import (
    Adapter,
    AdapterBase,
    Availability,
    Change,
    Plan,
    PresetError,
    Row,
    Skip,
    Written,
)
from i3paw.presets import files as filewrite
from i3paw.presets.transaction import apply, review
from i3paw.tools.i3 import Edit


class FileAdapter(AdapterBase):
    """A tool whose config is one text file, which is most of them."""

    def __init__(self, adapter_id: str, label: str, component: str, path: Path, guard: Guard) -> None:
        self.id = adapter_id
        self.label = label
        self.components = (component,)
        self.path = path
        self.guard = guard
        self.reloads = 0
        self.verifies = 0
        self.fail_reload = False
        self.fail_verify = False
        self.available_override: Availability | None = None

    def available(self) -> Availability:
        return self.available_override or Availability()

    def plan(self, changes):
        before = self.path.read_text(encoding="utf-8")
        after = before
        rows, skipped = [], []
        for change in changes:
            if change.value == "MISSING":
                skipped.append(Skip(change, "the font is not installed", self.components[0]))
                continue
            old = [line for line in before.splitlines() if line.startswith(change.key + " ")]
            if not old:
                raise PresetError(f"{change.where()}: {self.id} has no such key")
            after = after.replace(old[0], f"{change.key} = {change.value}")
            rows.append(Row(self.components[0], change.key, old[0].split("= ", 1)[1], change.value))
        edits = []
        if after != before:
            edits = [Edit(self.path, before, after, f"{self.id}: {len(rows)} keys", capture(self.path))]
        return Plan(adapter=self.id, edits=edits, rows=rows, skipped=skipped)

    def validate(self, plan):
        for edit in plan.edits:
            if "REFUSED" in edit.after:
                raise ValueError(f"{self.id} will not read that")

    def write(self, plan):
        return filewrite.write(plan, self.guard)

    def reload(self):
        self.reloads += 1
        if self.fail_reload:
            raise RuntimeError(f"{self.id} is not running")

    def verify(self, plan):
        self.verifies += 1
        if self.fail_verify:
            raise RuntimeError(f"{self.id} does not hold the new value")

    def restore(self, written):
        filewrite.restore(written, self.guard, reason="a later step failed")


def world(tmp_path: Path) -> tuple[dict[str, Adapter], FileAdapter, FileAdapter, Guard]:
    guard = Guard(data_root=tmp_path / "data", git=True)
    bar_path = tmp_path / "config.ini"
    bar_path.write_text("[bar/main]\nbackground = #000000\nradius = 0\n", encoding="utf-8")
    wm_path = tmp_path / "config"
    wm_path.write_text("gaps_inner = 0\nborder = 2\n", encoding="utf-8")
    bar = FileAdapter("polybar", "The bar", "polybar", bar_path, guard)
    wm = FileAdapter("i3", "The window manager", "i3", wm_path, guard)
    return {"polybar": bar, "i3": wm}, bar, wm, guard


def changes(bar_value="#1e1e2e", wm_value="12"):
    return {
        "polybar": [Change(tool="polybar", key="background", value=bar_value)],
        "i3": [Change(tool="i3", key="gaps_inner", value=wm_value)],
    }


def plans(adapters, wanted=None):
    wanted = wanted or changes()
    return [adapters[name].plan(wanted[name]) for name in wanted]


# -- the review -----------------------------------------------------------
def test_a_review_writes_nothing_and_shows_each_key_changing(tmp_path):
    adapters, bar, wm, _guard = world(tmp_path)
    before = bar.path.read_text(encoding="utf-8")
    checked = review(plans(adapters), adapters)
    assert checked.ok
    assert checked.changed
    assert bar.path.read_text(encoding="utf-8") == before
    table = checked.table()
    assert "The bar: 1 key" in table
    assert "background: #000000 -> #1e1e2e" in table
    assert "config.ini" in table


def test_a_review_refuses_a_file_that_moved_underneath_it(tmp_path):
    adapters, bar, _wm, _guard = world(tmp_path)
    ready = plans(adapters)
    bar.path.write_text("[bar/main]\nbackground = #111111\n", encoding="utf-8")
    checked = review(ready, adapters)
    assert not checked.ok
    assert "changed by something else" in checked.reason


def test_a_review_refuses_when_a_tool_refuses_the_candidate(tmp_path):
    adapters, bar, wm, _guard = world(tmp_path)
    before = (bar.path.read_text(), wm.path.read_text())
    checked = review(plans(adapters, changes(bar_value="REFUSED")), adapters)
    assert not checked.ok
    assert "will not read that" in checked.reason
    assert (bar.path.read_text(), wm.path.read_text()) == before


def test_a_review_refuses_a_tool_that_is_not_there(tmp_path):
    adapters, bar, _wm, _guard = world(tmp_path)
    bar.available_override = Availability(installed=False, config=False, reason="polybar is not installed")
    checked = review(plans(adapters), adapters)
    assert not checked.ok
    assert "The bar cannot be changed: polybar is not installed" in checked.reason


def test_a_review_says_which_entries_will_not_land(tmp_path):
    adapters, _bar, _wm, _guard = world(tmp_path)
    ready = plans(adapters, {"polybar": [Change(tool="polybar", key="background", value="MISSING")]})
    checked = review(ready, adapters)
    assert checked.ok
    assert not checked.changed
    assert "the font is not installed" in checked.table()


# -- applying -------------------------------------------------------------
def test_apply_writes_every_file_backs_up_and_then_reloads_and_verifies(tmp_path):
    adapters, bar, wm, _guard = world(tmp_path)
    report = apply(plans(adapters), adapters, guard=bar.guard)
    assert report.ok, report.reason
    assert "background = #1e1e2e" in bar.path.read_text(encoding="utf-8")
    assert "gaps_inner = 12" in wm.path.read_text(encoding="utf-8")
    assert (bar.path.parent / "config.ini.bak").exists()
    assert (wm.path.parent / "config.bak").exists()
    names = [step.name for step in report.steps]
    assert names.index("write") < names.index("reload") < names.index("verify")
    assert bar.reloads == wm.reloads == 1
    assert bar.verifies == wm.verifies == 1


def test_apply_with_nothing_to_change_writes_nothing(tmp_path):
    adapters, bar, wm, _guard = world(tmp_path)
    ready = plans(adapters, {"polybar": [Change(tool="polybar", key="background", value="MISSING")]})
    report = apply(ready, adapters, guard=bar.guard)
    assert report.ok
    assert "no key in this preset changes anything" in report.reason
    assert report.written == []
    assert bar.reloads == 0


def test_a_failed_verify_puts_every_file_back(tmp_path):
    adapters, bar, wm, guard = world(tmp_path)
    before = (bar.path.read_text(encoding="utf-8"), wm.path.read_text(encoding="utf-8"))
    wm.fail_verify = True
    report = apply(plans(adapters), adapters, guard=guard)
    assert not report.ok
    assert report.restored
    assert (bar.path.read_text(encoding="utf-8"), wm.path.read_text(encoding="utf-8")) == before
    assert report.failed_step().name == "verify"
    assert "did not take the change" in report.reason
    # both tools are asked to read their config again after the restore
    assert bar.reloads == 2 and wm.reloads == 2


def test_a_failed_reload_puts_every_file_back(tmp_path):
    adapters, bar, wm, guard = world(tmp_path)
    before = (bar.path.read_text(encoding="utf-8"), wm.path.read_text(encoding="utf-8"))
    wm.fail_reload = True
    report = apply(plans(adapters), adapters, guard=guard)
    assert not report.ok
    assert report.restored
    assert (bar.path.read_text(encoding="utf-8"), wm.path.read_text(encoding="utf-8")) == before
    assert "did not reload" in report.reason


def test_the_history_records_the_change_and_the_rollback(tmp_path):
    adapters, bar, wm, guard = world(tmp_path)
    wm.fail_verify = True
    apply(plans(adapters), adapters, guard=guard)
    summaries = [commit.summary for commit in guard.history(bar.path)]
    assert any("rollback" in summary for summary in summaries), summaries


def test_a_write_that_cannot_finish_leaves_the_earlier_files_untouched(tmp_path):
    adapters, bar, wm, guard = world(tmp_path)
    before = (bar.path.read_text(encoding="utf-8"), wm.path.read_text(encoding="utf-8"))
    ready = plans(adapters)
    # a second file for the bar, in a directory that is not there
    broken = Edit(tmp_path / "nowhere" / "config.ini", "", "[bar]\n", "broken", None)
    ready[0].edits = ready[0].edits + [broken]
    report = apply(ready, adapters, guard=guard)
    assert not report.ok
    assert (bar.path.read_text(encoding="utf-8"), wm.path.read_text(encoding="utf-8")) == before
    assert report.failed_step().name == "write"
