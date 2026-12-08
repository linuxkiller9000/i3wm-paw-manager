"""The GTK adapter: a look's GTK, icon and cursor values as one slice.

What this adapter adds to the interface is the part that is easy to get wrong:
a theme name that is not installed becomes a ``Skip`` with the sentence the user
will read, not a value written into a file that claims it; and ``notes`` says
which settings daemon owns XSETTINGS, because that is the reason a written name
can still not be what the desktop draws.

It is a thin layer on purpose. Planning is ``GtkSession.plan_options``,
validation is ``GtkSession.validate_edit``, and the write is
``GtkSession.apply``, which is the same pipeline the page uses: backup, atomic
write, commit, read back. Nothing here writes a file itself.
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from ..config.backup import Guard
from ..schema import appearance as schema
from ..tools.gtk import GtkSession, XSETTINGS_NAMES
from .adapter import (
    AdapterBase,
    Availability,
    Change,
    Font,
    Plan,
    PresetError,
    Row,
    Skip,
    Written,
)

#: Which component a key belongs to. The font key is a font slot, which is a
#: component of its own: a preset can leave "fonts" out and still set the theme.
KEY_COMPONENT = {
    "gtk-theme-name": "gtk",
    "gtk-icon-theme-name": "icons",
    "gtk-cursor-theme-name": "cursors",
    "gtk-cursor-theme-size": "cursors",
    "gtk-font-name": "fonts",
}

LIMITS = (
    "a libadwaita application ignores the theme name and draws its own theme",
    "a GTK2 application reads ~/.gtkrc-2.0, which this adapter does not write",
    "a Flatpak application needs an org.gtk.Gtk3theme runtime extension for the name to mean anything",
    "a running application keeps the settings it read at start; nothing is reloaded",
    "GTK3 has no monospace font key, so a monospace family cannot be set here",
)


class GtkAdapter(AdapterBase):
    """GTK settings, icon themes and cursor themes."""

    id = "gtk"
    label = "GTK settings, icons and cursors"
    components = ("gtk", "icons", "cursors", "fonts")

    def __init__(self, session: GtkSession | None = None, guard: Guard | None = None, **kw) -> None:
        self.session = session or GtkSession(guard=guard, **kw)
        self.guard = guard or self.session.guard
        self._before: dict[Path, str] = {}

    # -- what it is -------------------------------------------------------
    def component_for(self, change: Change) -> str:
        if change.key not in schema.GTK_BY_KEY:
            raise PresetError(
                f"{change.where()}: {change.key} is not a key GTK3 reads from settings.ini"
            )
        return KEY_COMPONENT.get(change.key, "gtk")

    def available(self) -> Availability:
        if not self.session.exists:
            return Availability(
                installed=True,
                config=False,
                reason=(
                    f"{self.session.path} does not exist; this app does not create it, because a "
                    "settings file it invented would replace the toolkit's own defaults"
                ),
            )
        return Availability(installed=True, config=True)

    # -- planning ---------------------------------------------------------
    def plan(self, changes: Sequence[Change]) -> Plan:
        plan = Plan(adapter=self.id)
        kept: dict[str, str] = {}
        current = self.session.values()
        for change in changes:
            component = self.component_for(change)
            problem = _validate(change)
            if problem is not None:
                raise PresetError(f"{change.where()}: {problem}")
            value, gap = self.session.check_value(change.key, change.value)
            if gap is not None:
                plan.skipped.append(Skip(change, gap.detail, component))
                continue
            if value is not None:
                kept[change.key] = value
                # a row per key, so the coverage table and the page's checkboxes
                # name the GTK component the look actually touches
                plan.rows.append(
                    Row(component, change.key, current.get(change.key), value, section="Settings")
                )
        if not kept:
            return plan
        edit = self.session.plan_options(kept)
        if edit is not None:
            plan.edits.append(edit)
        return plan

    def validate(self, plan: Plan) -> None:
        for edit in plan.edits:
            verdict = self.session.validate_edit(edit)
            if not verdict.ok:
                raise PresetError(f"{edit.path}: {verdict.message}")

    # -- writing ----------------------------------------------------------
    def write(self, plan: Plan) -> Written:
        if self.guard is None:
            raise PresetError("no backup guard, so nothing may be written")
        written = Written(adapter=self.id)
        for edit in plan.edits:
            if not edit.changed:
                continue
            self._before[edit.path] = edit.before
            result = self.session.apply([edit])
            if not result.ok:
                raise PresetError(f"{edit.path}: {result.reason or result.stage}")
            written.files.append(edit.path)
            if result.bak is not None:
                written.bak.append(result.bak)
            if result.commit is not None:
                written.commits.append(result.commit)
        return written

    def reload(self) -> None:
        """Nothing to reload: GTK reads these at application start.

        A settings daemon is the one thing that could pick a change up, and it
        reads its own store rather than this file, so asking it would be a
        pretend reload.
        """
        return None

    def verify(self, plan: Plan) -> None:
        """The file must hold what was written. That is all this can check.

        Whether the desktop is drawing it is a different question, answered by
        ``claims()`` and by ``notes()``: a daemon that owns XSETTINGS can
        override the file without changing a byte of it.
        """
        for edit in plan.edits:
            if not edit.changed:
                continue
            on_disk = edit.path.read_text(encoding="utf-8", errors="surrogateescape")
            if on_disk != edit.after:
                raise PresetError(f"{edit.path} does not hold what was written")

    def restore(self, written: Written) -> None:
        from ..config.atomic import write_bytes_atomic

        for path in written.files:
            previous = self._before.get(path)
            if previous is None:
                continue
            write_bytes_atomic(path, previous.encode("utf-8"))
            if self.guard is not None:
                self.guard.record(path, f"rollback: {path.name}")
        self.session.load()

    # -- what it cannot do ------------------------------------------------
    # -- fonts and assets -------------------------------------------------
    #: The settings.ini key each asset kind is written to. A look names a theme
    #: and this adapter writes the name; whether the theme is installed was
    #: checked before the change got here, and a name that is not installed is
    #: the engine's Skip with the gate's own sentence.
    ASSET_KEYS = {
        "gtk-theme": "gtk-theme-name",
        "icon-theme": "gtk-icon-theme-name",
        "cursor-theme": "gtk-cursor-theme-name",
    }

    def font_change(self, font: Font) -> Change | None:
        """The GTK font slot: settings.ini's one font key, "Family size"."""
        target = font.target.split(".", 1)[1] if "." in font.target else font.target
        if target != "ui":
            raise PresetError(
                f"GTK has no font slot called {target}: it has ui, and a monospace "
                "family has no key in GTK3 to go in"
            )
        family, size = _split_font(self.session.raw("gtk-font-name") or "")
        family = font.family or family
        if not family:
            return None
        if font.size is not None:
            size = str(font.size)
        return Change(
            "gtk", "gtk-font-name", f"{family} {size}".strip(), section="Settings",
            line=font.line,
        )

    def asset_change(self, asset) -> Change | None:
        key = self.ASSET_KEYS.get(asset.kind)
        if key is None:
            return None
        return Change("gtk", key, asset.name, section="Settings", line=asset.line)

    def claims(self) -> list[tuple[str, str, str]]:
        """What the daemon publishes for the settings that are written."""
        values = {key: value for key, value in self.session.values().items() if value}
        return self.session.claim(values)

    def notes(self) -> tuple[str, ...]:
        notes = list(LIMITS)
        state = self.session.xsettings()
        if state.running:
            published = [
                f"{XSETTINGS_NAMES[key]} = {state.published(key)}"
                for key in XSETTINGS_NAMES
                if state.published(key) is not None
            ]
            notes.insert(
                0,
                f"{state.owner} owns XSETTINGS, so this file is the fallback GTK reads only "
                "when that daemon is not running"
                + ("; it publishes " + ", ".join(published) if published else ""),
            )
        else:
            notes.insert(
                0, "no XSETTINGS manager is running, so GTK reads this file directly"
            )
        for key, value in self.session.values().items():
            if not value:
                continue
            asset = self.session.theme_asset(key, value)
            if asset is not None and not asset.ok:
                notes.append(f"{key} is already set to {value!r}, and {asset.detail}")
        return tuple(notes)


def _split_font(text: str) -> tuple[str, str]:
    """``Sans 10`` as (family, size): the size is the trailing number, if any."""
    tokens = text.strip().split()
    size = ""
    if tokens and tokens[-1].replace(".", "", 1).isdigit():
        size = tokens.pop()
    return " ".join(tokens), size


def _validate(change: Change) -> str | None:
    from ..schema.model import validate as validate_setting

    setting = schema.GTK_BY_KEY.get(change.key)
    if setting is None:
        return f"{change.key} is not a key this app knows"
    return validate_setting(setting, change.value)


__all__ = ["GtkAdapter", "KEY_COMPONENT", "LIMITS"]
