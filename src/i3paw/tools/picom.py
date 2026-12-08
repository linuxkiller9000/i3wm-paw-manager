"""A picom config as a session: read it, stage changes, check it, apply it.

picom has no dry-run flag, so the check here is a real run: the candidate is
written to a temporary file and picom is started against it on a private X
server (``xvfb-run`` when there is no display). A config picom refuses exits
non-zero before it ever composites, so "it kept running" is the pass. What that
catches and what it cannot is written down in ``check_picom``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import replace
from pathlib import Path

from .. import parsers
from ..config.apply import ApplyResult, apply_change, preview
from ..config.backup import Guard
from ..config.paths import Discovery
from ..config.reload import reload_tool
from ..config.state import FileState, capture
from ..parsers.picom import Group, ListValue, PicomDocument, RawText, Scalar, Statement
from ..schema import conditions, picom as schema
from ..schema.model import BOOL, ENUM, FLOAT, INT, validate as validate_setting
from .i3 import Edit, Validation

TRUTHY = {"yes", "true", "on", "1"}


# -- reading ---------------------------------------------------------------


def _unquote(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        inner = text[1:-1]
        return inner.replace('\\"', '"').replace("\\\\", "\\")
    return text


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _statement(nodes, key: str) -> Statement | None:
    for node in nodes:
        if isinstance(node, Statement) and node.name == key:
            return node
    return None


def _scalar_text(node: object) -> str:
    return node.value.strip() if isinstance(node, Scalar) else ""


def _list_items(value: object) -> list[str]:
    """The strings inside a libconfig list, ignoring separators."""
    if not isinstance(value, ListValue):
        return []
    out: list[str] = []
    for segment in value.segments:
        if isinstance(segment, Scalar):
            out.append(_unquote(segment.text))
        elif isinstance(segment, RawText):
            text = segment.text.strip()
            if text and text != ",":
                out.append(_unquote(text))
    return out


def _group_values(value: object) -> dict[str, str]:
    """name -> literal text inside a group, for one level."""
    out: dict[str, str] = {}
    if not isinstance(value, Group):
        return out
    for segment in value.segments:
        if isinstance(segment, Statement) and isinstance(segment.value, Scalar):
            out[segment.name] = segment.value.text.strip()
    return out


# -- writing ---------------------------------------------------------------


def literal(setting, text: str) -> str:
    """The libconfig literal for a value, from the text the UI holds."""
    value = (text or "").strip()
    if setting.kind == BOOL:
        return "true" if value.lower() in TRUTHY else "false"
    if setting.kind in (INT, FLOAT):
        return value
    if setting.kind == ENUM:
        return value if value in ("true", "false") else _quote(value)
    return _quote(value)


def _render_inline(entries: list[tuple[str, str]]) -> str:
    return "".join(f"{name} = {value}; " for name, value in entries).rstrip()


def _with_statement(doc: PicomDocument, key: str, value: object, *, sep: str = " = ") -> PicomDocument:
    nodes = list(doc.nodes)
    # The last statement for a key is the one picom uses, so that is the one to
    # change: writing the first would leave the effective value alone.
    for index in reversed(range(len(nodes))):
        node = nodes[index]
        if isinstance(node, Statement) and node.name == key:
            nodes[index] = replace(node, value=value, term=";")
            return PicomDocument(doc.text, tuple(nodes))
    if doc.text and not doc.text.endswith("\n"):
        nodes.append(RawText("\n"))
    nodes.append(Statement(key, sep, value, ";"))
    nodes.append(RawText("\n"))
    return PicomDocument(doc.text, tuple(nodes))


class PicomSession:
    tool = "picom"

    def __init__(
        self,
        discovery: Discovery,
        guard: Guard | None = None,
        picom_bin: str | None = None,
    ) -> None:
        self.discovery = discovery
        self.guard = guard
        self.picom_bin = picom_bin or os.environ.get("I3PAW_PICOM_BIN") or shutil.which("picom")
        self.paths: list[Path] = list(discovery.files)
        self.docs: dict[Path, PicomDocument] = {}
        self.states: dict[Path, FileState | None] = {}
        self.load()

    # -- loading ----------------------------------------------------------
    def load(self) -> None:
        self.docs = {}
        self.states = {}
        for path in self.paths:
            try:
                text = path.read_text(encoding="utf-8", errors="surrogateescape")
            except OSError:
                continue
            self.docs[path] = parsers.picom.parse(text)
            self.states[path] = capture(path)

    @property
    def primary(self) -> Path | None:
        return self.discovery.primary

    def _doc(self, path: Path | None = None) -> PicomDocument:
        target = path or self.primary
        if target is None or target not in self.docs:
            raise KeyError("no picom config is loaded")
        return self.docs[target]

    def text(self, path: Path | None = None) -> str:
        return self._doc(path).render()

    # -- reading ----------------------------------------------------------
    def value(self, setting) -> str | None:
        """The effective value: picom takes the last statement of a key."""
        found = [
            entry
            for entry in self._doc().entries()
            if entry.key == setting.name and "." not in entry.key
        ]
        if not found:
            return None
        raw = found[-1].value
        if setting.kind == BOOL:
            return "yes" if raw.lower() == "true" else "no"
        return _unquote(raw)

    def values(self) -> dict[str, str | None]:
        return {setting.name: self.value(setting) for setting in schema.ALL}

    def list_items(self, key: str) -> list[str]:
        node = _statement(self._doc().nodes, key)
        return _list_items(node.value) if node else []

    def wintypes(self, doc: PicomDocument | None = None) -> dict[str, dict[str, str]]:
        node = _statement((doc or self._doc()).nodes, "wintypes")
        out: dict[str, dict[str, str]] = {}
        if not node or not isinstance(node.value, Group):
            return out
        for segment in node.value.segments:
            if isinstance(segment, Statement) and isinstance(segment.value, Group):
                out[segment.name] = _group_values(segment.value)
        return out

    def rules(self) -> list[dict]:
        node = _statement(self._doc().nodes, "rules")
        out: list[dict] = []
        if not node or not isinstance(node.value, ListValue):
            return out
        modelled = {setting.name for setting in schema.RULE_ACTIONS}
        for segment in node.value.segments:
            if not isinstance(segment, Group):
                continue
            values = _group_values(segment)
            actions = {k: v for k, v in values.items() if k in modelled}
            extra = {k: v for k, v in values.items() if k not in modelled and k != "match"}
            out.append(
                {
                    "match": _unquote(values.get("match", "")),
                    "actions": actions,
                    "extra": extra,
                }
            )
        return out

    def animations(self) -> list[dict]:
        node = _statement(self._doc().nodes, "animations")
        out: list[dict] = []
        if not node or not isinstance(node.value, ListValue):
            return out
        for segment in node.value.segments:
            if not isinstance(segment, Group):
                continue
            values = _group_values(segment)
            triggers: list[str] = []
            suppressions: list[str] = []
            for inner in segment.segments:
                if not isinstance(inner, Statement):
                    continue
                if inner.name == "triggers":
                    triggers = _list_items(inner.value)
                elif inner.name == "suppressions":
                    suppressions = _list_items(inner.value)
            out.append(
                {
                    "triggers": triggers,
                    "suppressions": suppressions,
                    "preset": _unquote(values.get("preset", "")),
                    "direction": _unquote(values.get("direction", "")),
                    "duration": values.get("duration", ""),
                    "scale": values.get("scale", ""),
                }
            )
        return out

    # -- planning ---------------------------------------------------------
    def _edit(self, doc: PicomDocument, summary: str) -> Edit:
        path = self.primary
        assert path is not None
        return Edit(path, self.text(path), doc.render(), summary, self.states.get(path))

    def plan_options(self, changes: dict[str, str], doc: PicomDocument | None = None) -> Edit | None:
        doc = self._options(doc or self._doc(), changes)
        if doc is None:
            return None
        return self._edit(doc, f"{len(changes)} picom option{'s' if len(changes) != 1 else ''}")

    def _options(self, doc: PicomDocument, changes: dict[str, str]) -> PicomDocument | None:
        touched = 0
        for key, text in changes.items():
            setting = schema.BY_KEY.get(key)
            if setting is None:
                raise KeyError(f"{key} is not a picom option this app knows")
            problem = validate_setting(setting, text)
            if problem:
                raise ValueError(problem)
            doc = _with_statement(doc, key, Scalar(literal(setting, text)))
            touched += 1
        return doc if touched else None

    def plan_lists(self, lists: dict[str, list[str]], doc: PicomDocument | None = None) -> Edit | None:
        doc = self._lists(doc or self._doc(), lists)
        if doc is None:
            return None
        return self._edit(doc, f"{len(lists)} condition list{'s' if len(lists) != 1 else ''}")

    def _lists(self, doc: PicomDocument, lists: dict[str, list[str]]) -> PicomDocument | None:
        touched = 0
        for key, items in lists.items():
            for item in items:
                problems = conditions.problems_in(item)
                if problems:
                    raise ValueError(f"{key}: {problems[0]}")
            segments: list[object] = []
            for index, item in enumerate(items):
                if index:
                    segments.append(RawText(", "))
                segments.append(Scalar(_quote(item)))
            doc = _with_statement(doc, key, ListValue(tuple(segments)))
            touched += 1
        return doc if touched else None

    def plan_wintypes(
        self, cells: dict[tuple[str, str], str | None], doc: PicomDocument | None = None
    ) -> Edit | None:
        doc = self._wintypes(doc or self._doc(), cells)
        if doc is None:
            return None
        return self._edit(doc, f"{len(cells)} window-type value{'s' if len(cells) != 1 else ''}")

    def _wintypes(
        self, doc: PicomDocument, cells: dict[tuple[str, str], str | None]
    ) -> PicomDocument | None:
        if not cells:
            return None
        current = self.wintypes(doc)
        for (wintype, option), value in cells.items():
            if wintype not in schema.WINTYPES:
                raise ValueError(f"{wintype} is not a window type picom knows")
            setting = next((s for s in schema.WINTYPE_OPTIONS if s.name == option), None)
            if setting is None:
                raise ValueError(f"{option} is not a per-wintype option")
            block = current.setdefault(wintype, {})
            if value is None:
                block.pop(option, None)
            else:
                problem = validate_setting(setting, value)
                if problem:
                    raise ValueError(f"{wintype}: {problem}")
                block[option] = literal(setting, value)
            if not block:
                current.pop(wintype, None)
        lines = ["{"]
        for wintype in schema.WINTYPES:
            block = current.get(wintype)
            if not block:
                continue
            inner = " ".join(f"{name} = {value};" for name, value in block.items())
            lines.append(f"  {wintype} = {{ {inner} }};")
        lines.append("}")
        return _with_statement(doc, "wintypes", RawText("\n".join(lines)), sep=": ")

    def plan_rules(self, rules: list[dict], doc: PicomDocument | None = None) -> Edit | None:
        doc = self._rules(doc or self._doc(), rules)
        if doc is None:
            return None
        return self._edit(doc, f"{len(rules)} window rule{'s' if len(rules) != 1 else ''}")

    def _rules(self, doc: PicomDocument, rules: list[dict]) -> PicomDocument | None:
        rendered: list[str] = []
        for number, rule in enumerate(rules, start=1):
            match = (rule.get("match") or "").strip()
            if match:
                problems = conditions.problems_in(match)
                if problems:
                    raise ValueError(f"rule {number}: {problems[0]}")
            parts: list[str] = []
            if match:
                parts.append(f"match = {_quote(match)};")
            for setting in schema.RULE_ACTIONS:
                value = (rule.get("actions") or {}).get(setting.name)
                if value in (None, ""):
                    continue
                problem = validate_setting(setting, value)
                if problem:
                    raise ValueError(problem)
                parts.append(f"{setting.name} = {literal(setting, value)};")
            for name, value in (rule.get("extra") or {}).items():
                parts.append(f"{name} = {value};")
            if not parts:
                continue
            rendered.append("{ " + " ".join(parts) + " }")
        if rendered:
            body = "(\n\t" + ",\n\t".join(rendered) + ",\n)"
        else:
            body = "()"
        return _with_statement(doc, "rules", RawText(body))

    def plan_animations(self, scripts: list[dict], doc: PicomDocument | None = None) -> Edit | None:
        doc = self._animations(doc or self._doc(), scripts)
        if doc is None:
            return None
        return self._edit(doc, f"{len(scripts)} animation{'s' if len(scripts) != 1 else ''}")

    def _animations(self, doc: PicomDocument, scripts: list[dict]) -> PicomDocument | None:
        rendered: list[str] = []
        for script in scripts:
            triggers = [t for t in script.get("triggers", []) if t in schema.ANIMATION_TRIGGERS]
            if not triggers:
                raise ValueError("an animation needs at least one trigger")
            preset = script.get("preset") or ""
            if preset not in schema.ANIMATION_PRESETS:
                raise ValueError(f"{preset or 'no preset'} is not a picom animation preset")
            parts = ["triggers = [ " + ", ".join(_quote(t) for t in triggers) + " ];"]
            suppressions = [
                t for t in script.get("suppressions", []) if t in schema.ANIMATION_TRIGGERS
            ]
            if suppressions:
                parts.append(
                    "suppressions = [ " + ", ".join(_quote(t) for t in suppressions) + " ];"
                )
            parts.append(f"preset = {_quote(preset)};")
            for option in schema.PRESET_OPTIONS[preset]:
                value = (script.get(option) or "").strip()
                if not value:
                    continue
                if option == "direction":
                    if value not in schema.DIRECTIONS:
                        raise ValueError(f"{value} is not a direction; use up, down, left or right")
                    parts.append(f"direction = {_quote(value)};")
                else:
                    try:
                        number = float(value)
                    except ValueError as error:
                        raise ValueError(f"{option} must be a number") from error
                    if number < 0:
                        raise ValueError(f"{option} cannot be negative")
                    parts.append(f"{option} = {value};")
            rendered.append("{ " + " ".join(parts) + " }")
        body = "(\n\t" + ",\n\t".join(rendered) + ",\n)" if rendered else "()"
        return _with_statement(doc, "animations", RawText(body))

    def plan_mixed(
        self,
        *,
        options: dict[str, str] | None = None,
        lists: dict[str, list[str]] | None = None,
        wintypes: dict[tuple[str, str], str | None] | None = None,
        rules: list[dict] | None = None,
        animations: list[dict] | None = None,
    ) -> list[Edit]:
        """Everything staged in the picom pages, as one edit of one file.

        Each stage is applied to the document the previous one produced, so a
        page cannot quietly undo another page's change by writing from the
        original text.
        """
        doc: PicomDocument | None = self._doc()
        summaries: list[str] = []
        if options:
            doc = self._options(doc, options)
            summaries.append(f"{len(options)} picom option{'s' if len(options) != 1 else ''}")
        if lists:
            doc = self._lists(doc, lists)
            summaries.append(f"{len(lists)} condition list{'s' if len(lists) != 1 else ''}")
        if wintypes:
            doc = self._wintypes(doc, wintypes)
            summaries.append(f"{len(wintypes)} window-type value{'s' if len(wintypes) != 1 else ''}")
        if rules is not None:
            doc = self._rules(doc, rules)
            summaries.append(f"{len(rules)} window rule{'s' if len(rules) != 1 else ''}")
        if animations is not None:
            doc = self._animations(doc, animations)
            summaries.append(f"{len(animations)} animation{'s' if len(animations) != 1 else ''}")
        if doc is None:
            return []
        edit = self._edit(doc, ", ".join(summaries) or "picom change")
        return [edit] if edit.changed else []

    # -- checking ---------------------------------------------------------
    def validate_edit(self, edit: Edit) -> Validation:
        """Parse the candidate, then hand it to picom itself."""
        try:
            parsers.picom.parse(edit.after)
        except Exception as error:  # noqa: BLE001 - reported, not raised
            return Validation(False, "schema", f"the candidate does not parse: {error}")
        warnings = tuple(
            f"{setting.name} is deprecated in picom 13: {setting.help}"
            for setting in schema.ALL
            if setting.deprecated and _statement(parsers.picom.parse(edit.after).nodes, setting.name)
        )
        ok, checked_by, message = check_picom(
            edit.after,
            self.picom_bin,
            folder=self.primary.parent if self.primary else None,
        )
        return Validation(ok, checked_by, message, warnings)

    # -- applying ---------------------------------------------------------
    def apply(self, edits: list[Edit], *, reload: bool = False) -> ApplyResult:
        if self.guard is None:
            raise RuntimeError("no backup guard configured")
        result: ApplyResult | None = None
        for edit in edits:
            validation = self.validate_edit(edit)
            if not validation.ok:
                return ApplyResult(ok=False, path=edit.path, reason=validation.message)
            result = apply_change(
                edit.path,
                edit.after,
                guard=self.guard,
                expected=edit.state,
                validator=lambda data: _require(
                    data.decode("utf-8", "surrogateescape"), self.picom_bin
                ),
                reload=(lambda: reload_tool("picom")) if reload else None,
                summary=edit.summary,
            )
            if not result.ok:
                return result
            self.load()
        return result or ApplyResult(ok=True, path=self.primary or Path("."))


# -- the check itself ------------------------------------------------------


def advertised_backends(binary: str | None = None) -> tuple[str, ...]:
    """The backends the installed picom says it can load.

    picom prints them itself in ``--help``: "Possible values are: glx, xrender".
    A backend this build does not list is one it refuses at startup, so the app
    never writes one it has not read here.
    """
    exe = binary or os.environ.get("I3PAW_PICOM_BIN") or shutil.which("picom")
    if not exe:
        return ()
    try:
        out = subprocess.run(
            [exe, "--help"], capture_output=True, text=True, timeout=10
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ()
    for line in out.splitlines():
        if "Possible values are:" in line:
            listed = line.split("Possible values are:", 1)[1]
            found = tuple(
                word.strip(" .\n") for word in listed.replace("and", ",").split(",")
                if word.strip(" .\n")
            )
            return found
    return ()


def preferred_backend(binary: str | None = None) -> str:
    """The best backend this picom advertises, glx before xrender.

    With no picom installed there is nothing to ask, and xrender is the backend
    every build has ever had.
    """
    listed = advertised_backends(binary)
    if "glx" in listed:
        return "glx"
    if "xrender" in listed:
        return "xrender"
    return listed[0] if listed else "xrender"


def check_picom(
    text: str,
    binary: str | None = None,
    *,
    strict: bool = False,
    timeout: int = 8,
    folder: Path | None = None,
) -> tuple[bool, str, str]:
    """Start picom against this config and see whether it survives.

    Returns (ok, checked_by, message).

    What this catches, because picom itself refuses to start: libconfig syntax
    errors, an unknown backend or blur method, a malformed condition string in
    rules or in an exclude list, a rule whose keys picom cannot parse, and a
    config file that never sets ``backend``.

    What it cannot catch, because picom 13 silently ignores them: a value of the
    wrong type (``shadow = "yes"``), a key picom does not know, a number outside
    its documented range, and a window type that is not one of the fifteen.
    Those are the schema's job, and the schema is the only thing checking them.
    """
    if not binary:
        return (
            True,
            "schema",
            "picom is not installed here, so the file was parsed but never run",
        )
    # The probe is written next to the config it came from, because picom
    # resolves an @include relative to the config file's own directory: a probe
    # in /tmp fails on every include the real config relies on.
    handle = tempfile.NamedTemporaryFile(
        "w",
        suffix=".picomprobe",
        prefix="i3paw-",
        dir=str(folder) if folder else None,
        delete=False,
        encoding="utf-8",
    )
    handle.write(text)
    handle.close()
    probe = Path(handle.name)
    # The probe runs on a private X server when one is available, so a second
    # compositor never appears on the user's screen. That matters for the check
    # as much as for the eye: picom refuses to start next to a running
    # compositor ("Another composite manager is already running"), which would
    # reject a config that is perfectly good and grey out Apply for every picom
    # edit on the machine of anyone who runs picom at all.
    private = shutil.which("xvfb-run")
    command = [binary, "--config", str(probe)]
    runner = "picom"
    if private:
        command = [private, "-a"] + command
        runner = "picom on a private X server"
    elif not os.environ.get("DISPLAY"):
        probe.unlink(missing_ok=True)
        return (
            True,
            "schema",
            "no X display and no xvfb-run, so picom could not be started; only the file was parsed",
        )
    ok, checked_by, message = _run_probe(command, runner, timeout)
    if not ok and private and os.environ.get("DISPLAY") and _wants_the_gpu(message):
        # A GLX or EGL backend cannot start on a software server. The display the
        # config will really run on is the only honest place to ask.
        ok, checked_by, message = _run_probe([binary, "--config", str(probe)], "picom", timeout)
    probe.unlink(missing_ok=True)
    if ok and not strict and message == "picom accepted the config":
        message = "picom accepted the config and started"
    return (ok, checked_by, message)


GPU_WORDS = ("glx", "egl", "opengl", "libgl", "dri", "gpu", "context")


def _wants_the_gpu(message: str) -> bool:
    """Did the probe fail for want of a GPU rather than for the config's sake?"""
    lowered = message.lower()
    return any(word in lowered for word in GPU_WORDS)


def _run_probe(command: list[str], runner: str, timeout: int) -> tuple[bool, str, str]:
    """Start picom against the probe, read what it says, and never leave it running."""
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        out, err = proc.communicate(timeout=timeout)
        output = (err or "") + (out or "")
        code = proc.returncode
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        return (True, runner, f"picom started and kept running for {timeout}s")
    finally:
        if proc.poll() is None:
            _kill_group(proc)

    lines = [line.strip() for line in output.splitlines() if line.strip()]
    fatal = [line.split("] ", 1)[-1] for line in lines if "FATAL ERROR" in line or "ERROR ]" in line]
    if code != 0 and fatal:
        if "another composite manager is already running" in output.lower():
            return (
                True,
                runner,
                "picom accepted the config and claimed the screen; another compositor owns it",
            )
        return (False, runner, fatal[0])
    if code != 0:
        detail = lines[-1] if lines else f"picom exited {code}"
        if "display" in detail.lower() and "x server" not in runner:
            return (True, "schema", f"picom could not reach a display: {detail}")
        return (False, runner, detail)
    return (True, runner, "picom accepted the config")


def _kill_group(proc: subprocess.Popen) -> None:
    import signal

    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        proc.kill()
    try:
        proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def _require(text: str, binary: str | None) -> None:
    """The validator hook: raise with picom's own words when it refuses."""
    from ..config.apply import ValidationError

    ok, checked_by, message = check_picom(text, binary, strict=True)
    if not ok:
        raise ValidationError(f"{checked_by}: {message}")


def session_for(discovery: Discovery, guard: Guard | None = None) -> PicomSession:
    return PicomSession(discovery, guard)


__all__ = [
    "PicomSession",
    "advertised_backends",
    "preferred_backend",
    "check_picom",
    "literal",
    "preview",
    "session_for",
]
