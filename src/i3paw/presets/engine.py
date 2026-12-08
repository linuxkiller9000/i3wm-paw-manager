"""From a preset to plans: the one place a preset meets the tools.

Nothing here writes. `build()` turns a document into one `Plan` per adapter, plus
the list of entries that will not land and why, and that is what the diff dialog
shows and what the transaction then runs.

The filters all happen here, in one pass, which is why they cost almost nothing:

* a component left out (`exclude=`) or asked for alone (`only=`) never reaches an
  adapter at all;
* a tool with no adapter in this build is reported by name instead of silently
  dropping its entries;
* a font family that is not installed is dropped from its slot and named, while
  the size and weight still land, because that is the rule he set;
* an asset that is not there is reported, or refused when the preset says that is
  a failure.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Mapping, Sequence

from . import fonts as fontcheck
from . import vocabulary
from .adapter import Adapter, Asset, Change, Font, Plan, PresetError, Skip, Wallpaper
from .components import known, label, names
from .document import Preset
from .transaction import Review, review

# Which component an entry that is not a [[set]] belongs to, so that leaving a
# component out also leaves out the font and asset entries that go with it.
ASSET_COMPONENTS = {
    "icon-theme": "icons",
    "cursor-theme": "cursors",
    "gtk-theme": "gtk",
    "font": "fonts",
}
ASSET_TOOLS = {
    "icon-theme": "icons",
    "cursor-theme": "cursors",
    "gtk-theme": "gtk",
    "font": "fonts",
}


@dataclass
class Outcome:
    """A preset turned into plans, with everything that will not land."""

    preset: Preset
    plans: list[Plan] = field(default_factory=list)
    skipped: list[Skip] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return any(plan.changed for plan in self.plans)

    @property
    def tools(self) -> list[str]:
        return [plan.adapter for plan in self.plans]

    @property
    def components(self) -> list[str]:
        found: list[str] = []
        for plan in self.plans:
            for row in plan.rows:
                if row.component not in found:
                    found.append(row.component)
        for skip in self.skipped:
            if skip.component and skip.component not in found:
                found.append(skip.component)
        return found

    def review(self, adapters: Mapping[str, Adapter]) -> Review:
        return review(self.plans, adapters, skipped=self.skipped)

    def summary(self) -> str:
        parts = [self.preset.summary()]
        if self.skipped:
            parts.append(f"{len(self.skipped)} entr{'y' if len(self.skipped) == 1 else 'ies'} skipped")
        return ", ".join(parts)


def build(
    preset: Preset,
    adapters: Mapping[str, Adapter],
    *,
    exclude: Sequence[str] = (),
    only: Sequence[str] = (),
    font_reason: Callable[[str], str | None] = fontcheck.reason,
    gate=None,
) -> Outcome:
    """Turn a preset into plans, refusing anything a look may not do."""
    vocabulary.check_all(preset.sets)
    excluded = set(exclude)
    wanted = set(only)
    outcome = Outcome(preset=preset)
    by_tool: dict[str, list[Change]] = {}

    def left_out(component: str, entry) -> bool:
        if component in excluded:
            outcome.skipped.append(
                Skip(entry, f"{label(component)} is left out of this apply", component)
            )
            return True
        if wanted and component not in wanted:
            outcome.skipped.append(
                Skip(entry, f"only {names(wanted)} was asked for", component)
            )
            return True
        return False

    def usable(tool: str, entry, component: str):
        adapter = adapters.get(tool)
        if adapter is None:
            outcome.skipped.append(
                Skip(entry, f"nothing in this build changes {tool}", component)
            )
            return None
        availability = adapter.available()
        if not availability.usable:
            outcome.skipped.append(
                Skip(entry, availability.reason or f"{tool} cannot be changed", component)
            )
            return None
        return adapter

    def collect(tool: str, change: Change | None) -> None:
        if change is None:
            return
        by_tool.setdefault(change.tool, []).append(change)

    for change in preset.sets:
        adapter = adapters.get(change.tool)
        component = (
            adapter.component_for(change)
            if adapter is not None
            else (change.tool if known(change.tool) else "")
        )
        if left_out(component, change):
            continue
        if usable(change.tool, change, component) is None:
            continue
        collect(change.tool, change)

    for font in preset.fonts:
        component = "fonts"
        if left_out(component, font):
            continue
        tool = font.target.split(".")[0]
        adapter = usable(tool, font, component)
        if adapter is None:
            continue
        resolved: Font = font
        if font.family:
            why = font_reason(font.family)
            if why:
                outcome.skipped.append(
                    Skip(font, f"{why}, so the family is left alone", component)
                )
                resolved = font.with_family(None)
                if resolved.size is None and resolved.weight is None:
                    continue
        change = adapter.font_change(resolved)
        if change is None:
            outcome.skipped.append(
                Skip(font, f"{tool} has no {font.target} font line it can set here", component)
            )
            continue
        collect(tool, change)

    for asset in preset.assets:
        component = ASSET_COMPONENTS.get(asset.kind, "fonts")
        if left_out(component, asset):
            continue
        tool = ASSET_TOOLS.get(asset.kind, "fonts")
        adapter = usable(tool, asset, component)
        if adapter is None:
            continue
        if gate is None:
            outcome.skipped.append(
                Skip(asset, "nothing in this build checks what is installed", component)
            )
            continue
        why = gate.missing(asset.kind, asset.name)
        if why:
            if asset.on_missing == "fail":
                raise PresetError(f"{asset.where()}: {why}, and this preset says that is a failure")
            outcome.skipped.append(Skip(asset, why, component))
            continue
        change = adapter.asset_change(asset)
        if change is None:
            outcome.skipped.append(Skip(asset, f"{tool} does not set a {asset.kind}", component))
            continue
        collect(tool, change)

    for wallpaper in preset.wallpapers:
        component = "wallpaper"
        if left_out(component, wallpaper):
            continue
        adapter = usable("wallpaper", wallpaper, component)
        if adapter is None:
            continue
        change = adapter.wallpaper_change(wallpaper)
        if change is None:
            outcome.skipped.append(
                Skip(wallpaper, "nothing in this build sets a wallpaper", component)
            )
            continue
        collect("wallpaper", change)

    for tool, changes in by_tool.items():
        outcome.plans.append(adapters[tool].plan(changes))
    for plan in outcome.plans:
        outcome.skipped.extend(plan.skipped)
    return outcome
