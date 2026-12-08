"""The engine: a preset turned into plans, with every gap named.

The filters (exclusions, one component at a time), the font rule (sizes land,
families only when installed), the asset gate and the tools this build has no
adapter for are all decided here, so these tests are about what reaches an
adapter and what is reported instead of reaching one.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from i3paw.config.state import capture
from i3paw.presets import (
    AdapterBase,
    Asset,
    Availability,
    Change,
    Font,
    Plan,
    PresetError,
    Row,
    Wallpaper,
)
from i3paw.presets.document import Preset
from i3paw.presets.engine import build
from i3paw.tools.i3 import Edit


class FakeAdapter(AdapterBase):
    def __init__(self, adapter_id, component, path: Path, *, usable=True, reason="") -> None:
        self.id = adapter_id
        self.label = component
        self.components = (component,)
        self.path = path
        self.path.write_text("background = #000000\n", encoding="utf-8")
        self._usable = usable
        self._reason = reason
        self.seen: list[list[Change]] = []
        self.fonts: list[Font] = []

    def available(self):
        return Availability(installed=self._usable, config=self._usable, reason=self._reason)

    def font_change(self, font):
        if font.target.split(".")[0] != self.id:
            return None
        self.fonts.append(font)
        size = font.size if font.size is not None else 10
        family = font.family or "kept"
        return Change(tool=self.id, key=f"font:{font.target}", value=f"{family} {size}")

    def plan(self, changes):
        self.seen.append(list(changes))
        before = self.path.read_text(encoding="utf-8")
        rows = [Row(self.components[0], c.key, "#000000", c.value) for c in changes]
        after = before
        for change in changes:
            after += f"{change.key} = {change.value}\n"
        return Plan(
            adapter=self.id,
            edits=[Edit(self.path, before, after, "fake", capture(self.path))],
            rows=rows,
        )


def preset(**kw) -> Preset:
    base = dict(id="look", name="Look")
    base.update(kw)
    return Preset(**base)


def adapters(tmp_path):
    return {
        "i3": FakeAdapter("i3", "i3", tmp_path / "i3.conf"),
        "polybar": FakeAdapter("polybar", "polybar", tmp_path / "bar.ini"),
    }


def set_(tool, key, value, section=None):
    return Change(tool=tool, key=key, value=value, section=section)


# -- what reaches an adapter ---------------------------------------------
def test_each_tool_gets_one_plan_with_its_own_changes(tmp_path):
    made = adapters(tmp_path)
    doc = preset(sets=[set_("i3", "gaps_inner", "12"), set_("polybar", "radius", "12", "bar/main")])
    outcome = build(doc, made)
    assert [plan.adapter for plan in outcome.plans] == ["i3", "polybar"]
    assert [change.key for change in made["i3"].seen[0]] == ["gaps_inner"]
    assert [change.key for change in made["polybar"].seen[0]] == ["radius"]
    assert outcome.changed


def test_a_component_left_out_never_reaches_its_adapter(tmp_path):
    made = adapters(tmp_path)
    doc = preset(sets=[set_("i3", "gaps_inner", "12"), set_("polybar", "radius", "12", "bar/main")])
    outcome = build(doc, adapters=made, exclude=("polybar",))
    assert [plan.adapter for plan in outcome.plans] == ["i3"]
    assert made["polybar"].seen == []
    assert "The bar is left out of this apply" in str(outcome.skipped[0])


def test_one_component_at_a_time_keeps_only_that_component(tmp_path):
    made = adapters(tmp_path)
    doc = preset(sets=[set_("i3", "gaps_inner", "12"), set_("polybar", "radius", "12", "bar/main")])
    outcome = build(doc, made, only=("i3",))
    assert [plan.adapter for plan in outcome.plans] == ["i3"]
    assert "only The window manager was asked for" in str(outcome.skipped[0])


def test_a_tool_with_no_adapter_is_reported_by_name(tmp_path):
    doc = preset(sets=[set_("rofi", "width", "640")])
    outcome = build(doc, adapters(tmp_path))
    assert outcome.plans == []
    assert "nothing in this build changes rofi" in str(outcome.skipped[0])


def test_a_tool_that_is_not_there_is_reported_with_its_own_reason(tmp_path):
    made = adapters(tmp_path)
    made["i3"] = FakeAdapter("i3", "i3", tmp_path / "i3.conf", usable=False, reason="i3 is not installed")
    outcome = build(preset(sets=[set_("i3", "gaps_inner", "12")]), made)
    assert "i3 is not installed" in str(outcome.skipped[0])


def test_a_key_a_look_may_not_touch_refuses_the_whole_preset(tmp_path):
    doc = preset(sets=[set_("i3", "gaps_inner", "12"), set_("i3", "exec", "picom &")])
    with pytest.raises(PresetError, match="never changes what runs"):
        build(doc, adapters(tmp_path))


# -- fonts ----------------------------------------------------------------
def test_a_font_slot_lands_with_its_size_and_the_family_it_already_has(tmp_path):
    made = adapters(tmp_path)
    outcome = build(preset(fonts=[Font("i3.title", size=11)]), made, font_reason=lambda family: None)
    assert made["i3"].fonts[0].size == 11
    assert made["i3"].fonts[0].family is None
    assert outcome.changed


def test_a_missing_family_is_dropped_and_named_while_the_size_still_lands(tmp_path):
    made = adapters(tmp_path)
    doc = preset(fonts=[Font("i3.title", size=11, family="Inter")])
    outcome = build(doc, made, font_reason=lambda family: "Inter is not installed")
    assert made["i3"].fonts[0].family is None
    assert made["i3"].fonts[0].size == 11
    assert "Inter is not installed, so the family is left alone" in str(outcome.skipped[0])


def test_a_slot_that_is_only_a_missing_family_lands_nowhere(tmp_path):
    made = adapters(tmp_path)
    outcome = build(
        preset(fonts=[Font("i3.title", family="Inter")]),
        made,
        font_reason=lambda family: "Inter is not installed",
    )
    assert made["i3"].fonts == []
    assert outcome.plans == []


def test_an_installed_family_is_used(tmp_path):
    made = adapters(tmp_path)
    build(preset(fonts=[Font("i3.title", size=10, family="Inter")]), made, font_reason=lambda family: None)
    assert made["i3"].fonts[0].family == "Inter"


def test_a_slot_the_tool_does_not_have_is_reported(tmp_path):
    made = adapters(tmp_path)
    outcome = build(preset(fonts=[Font("gtk.ui", size=10)]), made, font_reason=lambda family: None)
    assert "nothing in this build changes gtk" in str(outcome.skipped[0])


# -- assets and wallpapers ------------------------------------------------
class Gate:
    def __init__(self, missing=None) -> None:
        self.missing_reason = missing

    def missing(self, kind, name):
        return self.missing_reason


def test_an_asset_is_reported_when_nothing_can_check_it(tmp_path):
    made = adapters(tmp_path)
    made["icons"] = FakeAdapter("icons", "icons", tmp_path / "icons.ini")
    outcome = build(preset(assets=[Asset("icon-theme", "Papirus-Dark")]), made)
    assert "nothing in this build checks what is installed" in str(outcome.skipped[0])


def test_an_asset_that_is_there_goes_to_the_adapter_that_sets_it(tmp_path):
    made = adapters(tmp_path)
    outcome = build(preset(assets=[Asset("icon-theme", "Papirus-Dark")]), made, gate=Gate())
    assert "nothing in this build changes icons" in str(outcome.skipped[0])


def test_a_missing_asset_is_skipped_or_refused_as_the_preset_says(tmp_path):
    made = adapters(tmp_path)
    made["icons"] = FakeAdapter("icons", "icons", tmp_path / "icons.ini")
    doc = preset(assets=[Asset("icon-theme", "Papirus-Dark", on_missing="skip")])
    outcome = build(doc, made, gate=Gate("Papirus-Dark is not installed"))
    assert "Papirus-Dark is not installed" in str(outcome.skipped[0])

    strict = preset(assets=[Asset("icon-theme", "Papirus-Dark", on_missing="fail")])
    with pytest.raises(PresetError, match="says that is a failure"):
        build(strict, made, gate=Gate("Papirus-Dark is not installed"))


def test_a_gtk_theme_belongs_to_the_gtk_component(tmp_path):
    made = adapters(tmp_path)
    made["gtk"] = FakeAdapter("gtk", "gtk", tmp_path / "settings.ini")
    doc = preset(assets=[Asset("gtk-theme", "Pawbird")])
    outcome = build(doc, made, gate=Gate())
    # the fake adapter sets no themes, so the entry is reported, and reported as
    # gtk's rather than as a tool nothing in this build can change
    assert "gtk does not set a gtk-theme" in str(outcome.skipped[0])

    left_out = build(doc, made, gate=Gate(), exclude=["gtk"])
    assert "GTK applications is left out" in str(left_out.skipped[0])


def test_a_wallpaper_with_no_adapter_is_reported(tmp_path):
    outcome = build(preset(wallpapers=[Wallpaper("generated")]), adapters(tmp_path))
    assert "nothing in this build changes wallpaper" in str(outcome.skipped[0])


# -- the review the dialog shows -----------------------------------------
def test_the_review_counts_the_entries_that_never_reached_an_adapter(tmp_path):
    made = adapters(tmp_path)
    doc = preset(sets=[set_("i3", "gaps_inner", "12"), set_("polybar", "radius", "12", "bar/main")])
    outcome = build(doc, made, exclude=("polybar",))
    checked = outcome.review(made)
    assert checked.ok
    table = checked.table()
    assert "The window manager: 1 key" in table
    assert "The bar" in table
    assert "left out of this apply" in table
