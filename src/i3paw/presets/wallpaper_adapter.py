"""The wallpaper adapter: one image, one setter, one X property.

This adapter is the one that changes something outside any config file. The plan
writes this app's own record of the choice and nothing else; ``reload`` runs the
setter, ``verify`` checks that the root window holds a pixmap afterwards, and
``restore`` writes the previous record back and runs the previous setter again.
That split is what the transaction wants: nothing reaches the screen until every
adapter's files are written and every gate has passed.

What it cannot do is stated in ``notes``: a manager that rotates the wallpaper
will undo this on its own timer, an i3 ``exec`` line that sets a wallpaper runs
at login and is not this app's to edit, and a setter that is not installed cannot
be used at all.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Sequence

from ..assets import WALLPAPER
from ..config.backup import Guard
from ..schema import appearance as schema
from ..tools import wallpaper as tools
from ..tools.wallpaper import Wallpaper, WallpaperSession
from .adapter import AdapterBase, Availability, Change, Plan, PresetError, Skip, Written

#: The keys a preset may name. A per-output change carries its monitor in
#: ``section`` as ``output.<name>``.
KEYS = ("setter", "mode", "image", "colour")


class WallpaperAdapter(AdapterBase):
    """The image behind the windows."""

    id = "wallpaper"
    label = "The wallpaper"
    components = ("wallpaper",)

    def __init__(
        self,
        session: WallpaperSession | None = None,
        guard: Guard | None = None,
        discovery=None,
        **kw,
    ) -> None:
        self.session = session or WallpaperSession(guard=guard, **kw)
        self.guard = guard or self.session.guard
        self.discovery = discovery
        self._before: dict[Path, str] = {}

    # -- what it is -------------------------------------------------------
    def available(self) -> Availability:
        setters = self.session.setters
        if not setters:
            return Availability(
                installed=False,
                config=True,
                reason=(
                    "no wallpaper setter is installed: feh, xwallpaper and hsetroot are all "
                    "missing, and this app does not install one"
                ),
            )
        return Availability(
            installed=True,
            config=True,
            running=bool(self.session.pixmap()),
        )

    # -- planning ---------------------------------------------------------
    def plan(self, changes: Sequence[Change]) -> Plan:
        plan = Plan(adapter=self.id)
        state = self.session.current()
        outputs = dict(state.outputs)
        for change in changes:
            key = change.key
            if key not in KEYS:
                raise PresetError(
                    f"{change.where()}: {key} is not a wallpaper setting this app knows"
                )
            problem = _validate(key, change.value)
            if problem is not None:
                raise PresetError(f"{change.where()}: {problem}")
            if change.section and change.section.startswith(tools.OUTPUT_PREFIX):
                monitor = change.section[len(tools.OUTPUT_PREFIX):]
                image, mode = outputs.get(monitor, (state.image, state.mode))
                if key == "image":
                    image = change.value
                elif key == "mode":
                    mode = change.value
                else:
                    raise PresetError(
                        f"{change.where()}: only an image and a mode can be set per output"
                    )
                outputs[monitor] = (image, mode)
                continue
            if key == "setter":
                state = replace(state, setter=change.value)
            elif key == "mode":
                state = replace(state, mode=change.value)
            elif key == "image":
                state = replace(state, image=change.value)
            elif key == "colour":
                state = replace(state, colour=change.value)
        state = replace(state, outputs=outputs)

        reason = self._refusal(state)
        if reason is not None:
            for change in changes:
                plan.skipped.append(Skip(change, reason, "wallpaper"))
            return plan
        edit = self.session.plan_state(state)
        if edit is not None:
            plan.edits.append(edit)
        return plan

    def _refusal(self, state: Wallpaper) -> str | None:
        """Why this wallpaper cannot be set here, or None."""
        setter = self.session.setters.get(state.setter)
        if setter is None or not setter.installed:
            return f"{state.setter or 'no setter'} is not installed on this machine"
        if state.colour:
            if not setter.colour:
                return f"{setter.name} cannot set a solid colour"
            return None
        if not state.image:
            return "a wallpaper needs an image or a colour"
        asset = self.session.gate.wallpaper(state.image)
        if not asset.ok:
            return asset.detail
        if state.mode not in setter.modes:
            return f"{setter.name} cannot {state.mode} on this build: {setter.detail}"
        return None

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
            result = self.session.apply([edit], run_setter=False)
            if not result.ok:
                raise PresetError(f"{edit.path}: {result.reason or result.stage}")
            written.files.append(edit.path)
            if result.bak is not None:
                written.bak.append(result.bak)
            if result.commit is not None:
                written.commits.append(result.commit)
        return written

    def reload(self) -> None:
        """Put the record on the screen. Raises when the setter refuses."""
        self.session.run_current()

    def verify(self, plan: Plan) -> None:
        self.session.verify_current()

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
        try:
            self.session.run_current()
        except Exception:  # noqa: BLE001 - the rollback of the file is the report
            pass

    # -- what it cannot do ------------------------------------------------
    def notes(self) -> tuple[str, ...]:
        notes: list[str] = []
        running = tools.managers_running()
        if running:
            notes.append(
                f"{', '.join(running)} is running and re-sets the wallpaper on its own timer, so "
                "this choice can be undone minutes later by it"
            )
        for launch in tools.launch_in_i3(self.discovery):
            notes.append(
                f"{launch.path.name} line {launch.line} already runs {launch.setter} at login; "
                "an exec line is not this app's to edit, so the last one to run wins"
            )
        missing = [name for name in schema.SETTERS if name not in self.session.setters]
        if missing:
            notes.append("not installed: " + ", ".join(missing))
        notes.append(
            "a solid colour is a root background pixel, not a pixmap, so _XROOTPMAP_ID is not "
            "the check for it"
        )
        return tuple(notes)


def _validate(key: str, value: str) -> str | None:
    from ..schema.model import validate as validate_setting

    setting = schema.WALLPAPER_BY_KEY.get(key)
    if setting is None:
        return f"{key} is not a wallpaper setting this app knows"
    return validate_setting(setting, value)


__all__ = ["KEYS", "WallpaperAdapter"]
