"""The terminal as a preset adapter: alacritty first, then Xresources.

This is the thin layer the preset engine talks to. Everything it does is a call
into ``tools.alacritty`` or ``tools.xresources``; nothing here writes a file by
hand, and the write path is the same ``apply_change`` the editor uses (validate,
``.bak``, atomic write, one commit, and the previous bytes back when the tool
refuses the result).

Which component a change belongs to is decided by the key, because one adapter
serves three: an alacritty key or an ``XTerm*``/``URxvt*`` key is the terminal,
``Xft.*`` is font rendering, ``Xcursor.*`` is the pointer. A key from none of
those namespaces is refused with the entry's own address rather than dropped.

What this adapter cannot do is in ``notes()``, in the words the diff shows.
"""

from __future__ import annotations

import os
from pathlib import Path

from ..config import fonts as font_gate
from ..config import terminals
from ..config.atomic import write_bytes_atomic
from ..config.apply import apply_change
from ..config.backup import Guard
from ..schema import alacritty as alacritty_schema
from ..schema import xresources as xresources_schema
from ..tools import alacritty as alacritty_tool
from ..tools import xresources as xresources_tool
from .adapter import (
    AdapterBase,
    Availability,
    Change,
    Plan,
    PresetError,
    Row,
    Skip,
    Written,
)


def _current(session, key: str) -> str | None:
    """What the file reads now, for the coverage row. None when it cannot say."""
    try:
        values = session.values()
    except Exception:  # noqa: BLE001 - a row without a current value is still a row
        return None
    return values.get(key)


def component_of(key: str) -> str:
    """Which of the three components a key belongs to."""
    if key.startswith("Xft."):
        return "fonts"
    if key.startswith("Xcursor."):
        return "cursors"
    if key.startswith("XTerm") or key.startswith("URxvt"):
        return "terminal"
    if key in alacritty_schema.BY_KEY:
        return "terminal"
    raise PresetError(f"{key} is not a key this adapter knows")


class TerminalAdapter(AdapterBase):
    """alacritty's TOML and the X resources channel, as one adapter."""

    id = "terminal"
    label = "The terminal"
    components = ("terminal", "fonts", "cursors")

    def __init__(
        self,
        *,
        env: dict[str, str] | None = None,
        home: str | Path | None = None,
        guard: Guard | None = None,
        detection=None,
        alacritty=None,
        xresources=None,
        fonts=None,
    ) -> None:
        self.env = dict(os.environ if env is None else env)
        self.home = Path(home) if home is not None else Path(self.env.get("HOME") or Path.home())
        self.guard = guard
        self.fonts = fonts or font_gate.check
        self.detection = detection or terminals.detect(env=self.env, home=self.home)
        self.alacritty = alacritty
        self.xresources = xresources
        self._before: dict[Path, bytes] = {}
        self._notes: list[str] = []
        if self.alacritty is None:
            found = terminals.find_config("alacritty", env=self.env, home=self.home)
            if found.exists:
                self.alacritty = alacritty_tool.AlacrittySession(
                    found, guard, env=self.env, home=self.home, fonts=self.fonts
                )
        if self.xresources is None:
            found = terminals.find_config("xterm", env=self.env, home=self.home)
            if found.exists:
                self.xresources = xresources_tool.XresourcesSession(
                    found, guard, env=self.env, home=self.home
                )

    @property
    def paths(self) -> list[Path]:
        """Every file this adapter can write, for the header and the review dialog."""
        out: list[Path] = []
        for session in (self.alacritty, self.xresources):
            if session is None:
                continue
            for path in session.files():
                if path not in out:
                    out.append(path)
        return out

    def validate_edit(self, edit):
        """The verdict for one edit, from the session that owns its file."""
        session = self.alacritty if edit.path in self._alacritty_files() else self.xresources
        if session is None:
            raise PresetError(f"{edit.path} belongs to no session this adapter holds")
        return session.validate_edit(edit)

    def apply(self, edits):
        """Write these edits the way the editor does, then reload and verify.

        The page and the preset transaction share one write path; this is that
        path for the page, which stages edits rather than a plan.
        """
        if self.guard is None:
            raise PresetError("no backup guard configured, so nothing may be written")
        result = None
        for edit in edits:
            session = self.alacritty if edit.path in self._alacritty_files() else self.xresources
            if session is None:
                raise PresetError(f"{edit.path} belongs to no session this adapter holds")
            verdict = session.validate_edit(edit)
            if not verdict.ok:
                raise PresetError(f"{edit.path}: {verdict.message}")
            result = session.apply([edit])
            if not result.ok:
                return result
        return result

    # -- what is there ----------------------------------------------------
    def available(self) -> Availability:
        chosen = self.detection.chosen
        configs = [session for session in (self.alacritty, self.xresources) if session]
        if not configs:
            return Availability(
                installed=chosen is not None,
                config=False,
                reason=(
                    "no alacritty config and no Xresources file: a preset's terminal "
                    "values have nowhere to land"
                ),
            )
        reason = ""
        if chosen is None:
            reason = "no terminal was detected; the config files that do exist are still usable"
        elif not chosen.writable:
            reason = f"{chosen.label}: {chosen.note}"
        running = None
        if chosen is not None:
            candidate = self.detection.candidate(chosen.id)
            running = bool(candidate and candidate.running)
        return Availability(installed=True, config=True, running=running, reason=reason)

    def component_for(self, change: Change) -> str:
        return component_of(change.key)

    # -- planning ---------------------------------------------------------
    def _session_for(self, key: str):
        if key in alacritty_schema.BY_KEY:
            if self.alacritty is None:
                raise PresetError(
                    f"{key} is an alacritty key, and no alacritty config was found"
                )
            return self.alacritty
        if key in xresources_schema.BY_KEY:
            if self.xresources is None:
                raise PresetError(
                    f"{key} is an X resource, and there is no ~/.Xresources for it to live in"
                )
            return self.xresources
        raise PresetError(f"{key} is not a key this adapter knows")

    def plan(self, changes) -> Plan:
        plan = Plan(adapter=self.id)
        alacritty_changes: dict[str, str] = {}
        xresources_changes: dict[str, str] = {}
        for change in changes:
            component_of(change.key)
            session = self._session_for(change.key)
            if session is self.alacritty:
                alacritty_changes[change.key] = change.value
            else:
                xresources_changes[change.key] = change.value
        for session, wanted in (
            (self.alacritty, alacritty_changes),
            (self.xresources, xresources_changes),
        ):
            if session is None or not wanted:
                continue
            result = session.plan_changes(wanted)
            plan.edits.extend(result.edits)
            for key, value in wanted.items():
                plan.rows.append(Row(component_of(key), key, _current(session, key), value))
            for key, reason in result.skipped:
                plan.skipped.append(
                    Skip(change=_find(changes, key), reason=reason, component=component_of(key))
                )
        return plan

    # -- checking ---------------------------------------------------------
    def validate(self, plan: Plan) -> None:
        for edit in plan.edits:
            if not edit.changed:
                continue
            session = self.alacritty if edit.path in self._alacritty_files() else self.xresources
            if session is None:
                raise PresetError(f"{edit.path} belongs to no session this adapter holds")
            verdict = session.validate_edit(edit)
            plan.validations.append(verdict)
            if not verdict.ok:
                raise PresetError(f"{edit.path}: {verdict.message}")

    def _alacritty_files(self) -> set[Path]:
        return set(self.alacritty.files()) if self.alacritty else set()

    def _xresources_files(self) -> set[Path]:
        return set(self.xresources.files()) if self.xresources else set()

    # -- writing ----------------------------------------------------------
    def write(self, plan: Plan) -> Written:
        if self.guard is None:
            raise PresetError("no backup guard configured, so nothing may be written")
        written = Written(adapter=self.id)
        for edit in plan.edits:
            if not edit.changed:
                continue
            result = apply_change(
                edit.path,
                edit.after,
                guard=self.guard,
                expected=edit.state,
                summary=edit.summary,
            )
            if not result.ok:
                raise PresetError(f"{edit.path}: {result.reason or result.stage}")
            self._before[edit.path] = edit.before.encode("utf-8")
            written.files.append(edit.path)
            if result.bak is not None:
                written.bak.append(result.bak)
            if result.commit is not None:
                written.commits.append(result.commit)
        return written

    def reload(self) -> None:
        """alacritty re-reads its own files on save; X resources need xrdb."""
        if self.xresources is not None and self._xresources_files():
            try:
                for path in self._xresources_files():
                    self.xresources.merge(path)
            except RuntimeError as error:
                self._notes.append(f"xrdb was not asked to merge: {error}")

    def verify(self, plan: Plan) -> None:
        alacritty_files = self._alacritty_files()
        for edit in plan.edits:
            if not edit.changed:
                continue
            if edit.path in alacritty_files and self.alacritty is not None:
                probe = self.alacritty.probe_file(edit.path)
                if probe.ok is False:
                    raise PresetError(f"{edit.path}: {probe.detail}")
                if not probe.ran:
                    self._notes.append(probe.detail)
        if self.xresources is not None and self._xresources_files():
            if not self.xresources.query():
                self._notes.append(
                    "the X server's resource database was not read back, so the merge is unverified"
                )

    def restore(self, written: Written) -> None:
        """Put every file back to the bytes it had before the write."""
        for path in written.files:
            data = self._before.get(path)
            if data is None:
                continue
            write_bytes_atomic(path, data)
            if self.guard is not None:
                self.guard.record(path, f"restore: {path.name} after a failed preset")

    # -- what the check cannot catch --------------------------------------
    def notes(self) -> tuple[str, ...]:
        notes = [
            "alacritty has no validator: the app runs the real binary on the file and reads "
            "its own \"Unable to load config\" line, because alacritty falls back to its "
            "defaults on a bad config and still exits 0",
            "a key alacritty does not know is only a warning there (\"Unused config key\"), "
            "so the app's own key list is what stops a typo",
            "an X resource reaches only a window opened after the merge; xterm and urxvt "
            "read their resources when they start",
            "a font family is written only when fc-match resolves it back to the same family",
            "opacity needs a compositor to show at all, and padding is scaled by DPI",
        ]
        if self.alacritty is not None and self.alacritty.live_reload() is False:
            notes.append(
                "this alacritty sets general.live_config_reload = false, so it will not "
                "re-read the file until it is restarted"
            )
        if self.xresources is None:
            notes.append(
                "there is no ~/.Xresources, so the Xft and Xcursor values have nowhere to go"
            )
        return tuple(notes)


def _find(changes, key: str) -> Change:
    for change in changes:
        if change.key == key:
            return change
    return Change(tool="terminal", key=key, value="")


def adapter_for(*, env=None, home=None, guard=None, **kw) -> TerminalAdapter:
    return TerminalAdapter(env=env, home=home, guard=guard, **kw)


__all__ = ["TerminalAdapter", "adapter_for", "component_of"]
