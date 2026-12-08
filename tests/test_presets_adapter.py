"""The adapter interface, pinned by a fake adapter.

The four tools in this app and the tools the other agents are building all go
through the same five methods. These tests are the contract: what a change looks
like, what a plan carries, what a skip says, and what an adapter has to answer
before the transaction may write anything.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from i3paw.config.state import FileState
from i3paw.presets import (
    COMPONENTS,
    Adapter,
    AdapterBase,
    Availability,
    Change,
    Plan,
    PresetError,
    Skip,
    Written,
    known,
    label,
    names,
)
from i3paw.tools.i3 import Edit, Validation


class FakeAdapter(AdapterBase):
    """The smallest adapter that can be part of a preset."""

    id = "polybar"
    label = "The bar"
    components = ("polybar",)

    def __init__(self, text: str = "background = #000000\n", path: Path | None = None) -> None:
        self.text = text
        self.path = path or Path("/tmp/fake-config")
        self.plan_calls: list[list[Change]] = []
        self.reloads = 0
        self.verifies = 0

    def plan(self, changes):
        self.plan_calls.append(list(changes))
        edits = []
        for change in changes:
            if change.key == "unknown":
                raise PresetError(f"{change.where()}: the bar has no such key")
            if change.value == "":
                continue  # nothing to write: the value already reads that way
            after = self.text.replace("#000000", change.value)
            edits.append(
                Edit(self.path, self.text, after, f"{change.key}: {change.value}",
                     FileState("abc", 1, 2))
            )
        return Plan(adapter=self.id, edits=edits)

    def validate(self, plan):
        plan.validations.append(Validation(ok=True, checked_by="the fake's own parser"))

    def write(self, plan):
        return Written(adapter=self.id, files=plan.files)

    def reload(self):
        self.reloads += 1

    def verify(self, plan):
        self.verifies += 1

    def restore(self, written):
        return None

    def notes(self):
        return ("the fake has no validator of its own",)


def change(key="background", value="#1e1e2e", **kw) -> Change:
    return Change(tool="polybar", key=key, value=value, **kw)


# -- a change -------------------------------------------------------------
def test_a_change_reads_as_the_entry_it_came_from():
    assert change(section="bar/main", file="config.ini").where() == "polybar config.ini [bar/main] background"
    assert change().where() == "polybar background"


def test_a_change_keeps_the_line_it_came_from():
    assert Change(tool="i3", key="gaps_inner", value="12", line=42).line == 42


# -- a plan ---------------------------------------------------------------
def test_a_plan_names_the_files_it_would_change():
    adapter = FakeAdapter()
    plan = adapter.plan([change()])
    assert plan.changed
    assert plan.files == [adapter.path]


def test_a_plan_that_changes_nothing_has_no_files():
    adapter = FakeAdapter()
    plan = adapter.plan([change(value="")])
    assert not plan.changed
    assert plan.files == []


def test_a_plan_carries_the_fingerprint_each_file_was_read_in():
    adapter = FakeAdapter()
    plan = adapter.plan([change()])
    assert plan.fingerprints[adapter.path].sha256 == "abc"


def test_two_plans_for_one_adapter_fold_together():
    adapter = FakeAdapter()
    one = adapter.plan([change()])
    two = adapter.plan([change(key="foreground", value="#ffffff")])
    folded = one.extend(two)
    assert len(folded.edits) == 2


def test_a_plan_cannot_swallow_another_adapter_s_work():
    with pytest.raises(ValueError):
        Plan(adapter="polybar").extend(Plan(adapter="i3"))


def test_a_plan_s_diff_names_each_file():
    adapter = FakeAdapter()
    text = adapter.plan([change()]).diff()
    assert str(adapter.path) in text
    assert "-#000000" in text or "background = #000000" in text


# -- a skip ---------------------------------------------------------------
def test_a_skip_says_which_entry_did_not_land_and_why():
    skipped = Skip(change(), "Inter is not installed", component="fonts")
    text = str(skipped)
    assert "polybar background" in text
    assert "Inter is not installed" in text
    assert skipped.component == "fonts"


# -- what an adapter has to answer ---------------------------------------
def test_an_adapter_serving_one_component_places_every_change_in_it():
    adapter = FakeAdapter()
    assert adapter.component_for(change()) == "polybar"


def test_an_adapter_serving_several_components_has_to_choose_and_says_so():
    class Many(AdapterBase):
        id = "gtk"
        label = "GTK"
        components = ("gtk", "icons", "cursors")

    with pytest.raises(PresetError) as caught:
        Many().component_for(Change(tool="gtk", key="theme", value="Adwaita"))
    assert "gtk theme" in str(caught.value)


def test_an_adapter_that_declares_no_component_is_refused():
    class Nothing(AdapterBase):
        id = "nothing"

    with pytest.raises(PresetError):
        Nothing().component_for(Change(tool="nothing", key="x", value="y"))


def test_a_fake_adapter_satisfies_the_interface():
    assert isinstance(FakeAdapter(), Adapter)


def test_the_interface_covers_the_steps_a_transaction_runs():
    for name in ("available", "component_for", "plan", "validate", "write", "reload", "verify", "restore", "notes"):
        assert hasattr(FakeAdapter(), name), name


def test_an_adapter_says_what_its_own_check_cannot_catch():
    assert FakeAdapter().notes() == ("the fake has no validator of its own",)


# -- availability ---------------------------------------------------------
def test_a_tool_that_is_installed_without_a_config_is_still_usable():
    assert Availability(installed=True, config=True).usable
    assert not Availability(installed=True, config=False, reason="no config to read").usable
    assert not Availability(installed=False, config=False, reason="not installed").usable


# -- the shared component vocabulary -------------------------------------
def test_the_components_every_adapter_shares_are_known_by_id():
    for component in COMPONENTS:
        assert known(component.id)
        assert label(component.id) == component.label
    assert not known("screensaver")


def test_components_read_as_one_phrase_in_the_shared_order():
    assert names({"polybar", "i3"}) == "The window manager and the bar"
    assert names({"gtk"}) == "GTK applications"
    assert names({"picom", "i3", "polybar"}) == "The window manager, the compositor and the bar"
    assert names(set()) == "nothing"


def test_the_seven_components_the_plan_names_are_all_here():
    for component in ("i3", "picom", "polybar", "dunst", "rofi", "terminal", "gtk",
                      "wallpaper", "icons", "cursors", "fonts"):
        assert known(component), component
