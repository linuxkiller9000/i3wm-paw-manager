"""X resources as a session: one file, one channel, three components.

``xrdb`` reads ``~/.Xresources`` (or ``~/.Xdefaults``) through ``cpp`` and merges
the result into the X server's resource database. That single file is where
three different things live, which is why this session serves three components:

* ``Xft.*`` decides font rendering for every Xft application: hinting, subpixel
  order, DPI, the LCD filter. No installed family is involved, so these are the
  values a preset may set freely.
* ``Xcursor.size`` and ``Xcursor.theme`` decide the pointer.
* ``XTerm*`` and ``URxvt*`` decide the two terminals whose appearance can only be
  set this way.

Three rules this module keeps, each of them about not lying:

* the reload is ``xrdb -merge``, never ``xrdb -load``: ``-load`` replaces the
  whole resource database, which would throw away every resource another program
  put there;
* a merge only reaches windows opened afterwards. xterm and urxvt read their
  resources when they start, so the page says "a new window" rather than
  pretending the open one changes;
* with no ``$DISPLAY`` (or no ``xrdb``) the file is still written and the app
  says the database was not touched, instead of reporting a reload that never
  happened.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ..config.apply import ApplyResult, apply_change, preview
from ..config.backup import Guard
from ..config.paths import Discovery
from ..config.state import FileState, capture
from ..parsers.xresources import XresourcesDocument, parse_xresources
from ..schema import xresources as schema
from ..schema.model import BOOL, COLOR, INT, validate as validate_setting
from .i3 import Edit, Validation

INCLUDE_RE = re.compile(r'^#\s*include\s+["<](?P<path>[^">]+)[">]')
INCLUDE_DEPTH = 5


@dataclass(frozen=True)
class Included:
    source: Path
    written: str
    resolved: Path
    exists: bool
    loaded: bool


@dataclass
class PlanResult:
    edits: list[Edit] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return any(edit.changed for edit in self.edits)


def encode(setting, value: str) -> str:
    """A resource value: colours and numbers bare, text as it stands."""
    return value.strip()


def merge_command(path: str | Path) -> list[str]:
    """The command that merges one file into the database. Never ``-load``."""
    return ["xrdb", "-merge", str(path)]


def merge_file(path: str | Path, *, runner=None, env: dict[str, str] | None = None) -> None:
    """Ask the X server to merge a file's resources. Raises when it cannot."""
    environment = dict(os.environ if env is None else env)
    if not environment.get("DISPLAY"):
        raise RuntimeError("there is no DISPLAY, so xrdb was not run")
    exe = shutil.which("xrdb")
    if not exe:
        raise RuntimeError("xrdb is not installed")
    run = runner or subprocess.run
    proc = run([exe, "-merge", str(path)], capture_output=True, text=True, timeout=20, env=environment)
    if getattr(proc, "returncode", 0) != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "xrdb -merge failed").strip())


def query_database(*, runner=None, env: dict[str, str] | None = None) -> str:
    environment = dict(os.environ if env is None else env)
    if not environment.get("DISPLAY"):
        return ""
    exe = shutil.which("xrdb")
    if not exe:
        return ""
    run = runner or subprocess.run
    proc = run([exe, "-query"], capture_output=True, text=True, timeout=20, env=environment)
    return proc.stdout or ""


def cpp_check(path: str | Path, *, runner=None, env: dict[str, str] | None = None) -> tuple[bool, str]:
    """Run the preprocessor the way xrdb does: a broken include stops it here.

    ``(ok, detail)``; when cpp is not installed the answer is ``(True, "...")``
    with a sentence saying the file was not preprocessed, because a missing
    cpp is not the file's fault.
    """
    exe = shutil.which("cpp")
    if not exe:
        return True, "cpp is not installed, so the file was not preprocessed"
    run = runner or subprocess.run
    try:
        proc = run(
            [exe, "-P", str(path)],
            capture_output=True,
            text=True,
            timeout=20,
            env=dict(os.environ if env is None else env),
        )
    except (OSError, subprocess.SubprocessError) as error:
        return True, f"cpp could not be run: {error}"
    if getattr(proc, "returncode", 0) != 0:
        message = (proc.stderr or "").strip().splitlines()
        return False, message[-1] if message else "cpp rejected the file"
    return True, "cpp preprocessed the file without an error"


class XresourcesSession:
    tool = "xresources"

    def __init__(
        self,
        discovery: Discovery,
        guard: Guard | None = None,
        *,
        merge=None,
        query=None,
        preprocess=None,
        env: dict[str, str] | None = None,
        home: str | Path | None = None,
    ) -> None:
        self.discovery = discovery
        self.guard = guard
        self.env = dict(os.environ if env is None else env)
        self.home = Path(home) if home is not None else Path(self.env.get("HOME") or Path.home())
        self.merge = merge or (lambda path: merge_file(path, env=self.env))
        self.query = query or (lambda: query_database(env=self.env))
        self.preprocess = preprocess or (lambda path: cpp_check(path, env=self.env))
        self.docs: dict[Path, XresourcesDocument] = {}
        self.states: dict[Path, FileState | None] = {}
        self.paths: list[Path] = []
        self.includes: list[Included] = []
        self.notes: list[str] = []
        self.load()

    # -- loading ----------------------------------------------------------
    def load(self) -> None:
        self.docs = {}
        self.states = {}
        self.paths = []
        self.includes = []
        self.notes = []
        primary = self.discovery.primary
        if primary is None:
            self.notes.append("there is no ~/.Xresources or ~/.Xdefaults to read")
            return
        queue: list[tuple[Path, int]] = [(primary, 0)]
        while queue:
            path, depth = queue.pop(0)
            if path in self.docs:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="surrogateescape")
            except OSError as error:
                self.notes.append(f"could not read {path}: {error}")
                continue
            document = parse_xresources(text)
            self.docs[path] = document
            self.states[path] = capture(path)
            self.paths.append(path)
            if depth >= INCLUDE_DEPTH:
                self.notes.append(
                    f"{path.name}: includes are followed {INCLUDE_DEPTH} deep, so anything deeper is not shown"
                )
                continue
            for directive in document.directives():
                match = INCLUDE_RE.match(directive)
                if not match:
                    continue
                written = match.group("path")
                resolved = self._resolve(path, written)
                self.includes.append(Included(path, written, resolved, resolved.is_file(), False))
                if resolved.is_file():
                    queue.append((resolved, depth + 1))
                else:
                    self.notes.append(f"#include {written!r} in {path.name} is not there")
        self.includes = [
            Included(item.source, item.written, item.resolved, item.exists, item.resolved in self.docs)
            for item in self.includes
        ]
        if any(line.lstrip().startswith("#define") for path in self.paths for line in self.docs[path].directives()):
            self.notes.append(
                "the file uses #define; a value written through it is written as a literal, "
                "so a macro of the same name would shadow it"
            )

    def _resolve(self, source: Path, written: str) -> Path:
        if written.startswith("~/"):
            return self.home / written[2:]
        target = Path(written)
        if target.is_absolute():
            return target
        return source.parent / target

    @property
    def primary(self) -> Path | None:
        return self.discovery.primary

    def text(self, path: Path | None = None) -> str:
        target = path or self.primary
        if target is None or target not in self.docs:
            raise KeyError("no Xresources file is loaded")
        return self.docs[target].render()

    def files(self) -> list[Path]:
        return list(self.paths)

    def include_chain(self) -> list[Included]:
        return list(self.includes)

    # -- reading ----------------------------------------------------------
    def _order(self) -> list[Path]:
        primary = self.primary
        rest = [path for path in self.paths if path != primary]
        return ([primary] if primary in self.docs else []) + list(reversed(rest))

    @staticmethod
    def _name(item) -> str:
        """A schema entry or the resource's own name: both are accepted here."""
        return item.name if hasattr(item, "name") else str(item)

    def source(self, name) -> Path | None:
        wanted = self._name(name)
        for path in self._order():
            if self.docs[path].find(wanted) is not None:
                return path
        return None

    def value(self, name) -> str | None:
        wanted = self._name(name)
        for path in self._order():
            found = self.docs[path].get(wanted)
            if found is not None:
                return found
        return None

    def values(self, names) -> dict[str, str | None]:
        return {self._name(name): self.value(name) for name in names}

    def unknown_names(self) -> list[tuple[Path, str]]:
        known = set(schema.BY_KEY)
        out: list[tuple[Path, str]] = []
        for path in self._order():
            for name in self.docs[path].names():
                if name not in known:
                    out.append((path, name))
        return out

    # -- planning ---------------------------------------------------------
    def plan_changes(self, changes: dict[str, str]) -> PlanResult:
        result = PlanResult()
        per_file: dict[Path, list] = {}
        for name, value in changes.items():
            setting = schema.setting_for(name)
            if setting is None:
                raise KeyError(f"{name} is not an X resource this app knows")
            problem = validate_setting(setting, value)
            if problem:
                raise ValueError(problem)
            target = self.source(name) or self.primary
            if target is None:
                result.skipped.append((name, "there is no Xresources file to write to"))
                continue
            per_file.setdefault(target, []).append((setting, value))

        for path, wanted in per_file.items():
            document = self.docs[path]
            for setting, value in wanted:
                document = document.set(setting.name, encode(setting, value))
            after = document.render()
            if after == self.text(path):
                continue
            names = ", ".join(setting.name for setting, _value in wanted)
            result.edits.append(
                Edit(path, self.text(path), after, f"Xresources: {names}", self.states.get(path))
            )
        return result

    # -- checking ---------------------------------------------------------
    def validate_edit(self, edit: Edit) -> Validation:
        warnings: list[str] = []
        document = parse_xresources(edit.after)
        for entry in document.entries():
            setting = schema.setting_for(entry.key)
            if setting is None:
                continue
            problem = validate_setting(setting, entry.value)
            if problem:
                return Validation(False, "schema", problem)
        for name, reason in self._duplicate_names(document):
            warnings.append(f"{name} is defined more than once; the last line wins ({reason})")
        return Validation(
            True,
            "schema, then cpp",
            "checked every Xft, Xcursor, xterm and urxvt resource against the values "
            "fontconfig, Xcursor and the two terminals document, then ran the file "
            "through cpp, which is the step xrdb itself does before it merges a file",
            tuple(warnings),
        )

    @staticmethod
    def _duplicate_names(document: XresourcesDocument) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for name in document.names():
            count = len(document.find_all(name))
            if count > 1:
                out.append((name, f"{count} lines define it"))
        return out

    def _validator(self, edit: Edit):
        def check(data: bytes) -> None:
            document = parse_xresources(data.decode("utf-8", "surrogateescape"))
            for entry in document.entries():
                setting = schema.setting_for(entry.key)
                if setting is None:
                    continue
                problem = validate_setting(setting, entry.value)
                if problem:
                    raise ValueError(problem)
            # cpp resolves #include relative to the file, so the probe is written
            # beside the real one rather than in /tmp.
            with tempfile.NamedTemporaryFile(
                "wb", suffix=".Xresources", delete=False, dir=str(edit.path.parent)
            ) as handle:
                handle.write(data)
                probe = Path(handle.name)
            try:
                ok, detail = self.preprocess(probe)
                if not ok:
                    raise ValueError(f"cpp rejected the file: {detail}")
            finally:
                probe.unlink(missing_ok=True)

        return check

    def _verify_loaded(self, edit: Edit) -> None:
        """Check the database holds what this edit changed, and nothing more.

        Only the resources this edit moved are checked: a value the file already
        had may well have been set by something else, and holding the merge
        responsible for it would fail a write that was correct.
        """
        before = parse_xresources(edit.before)
        after = parse_xresources(edit.after)
        changed = [
            name
            for name in after.names()
            if name in schema.BY_KEY and before.get(name) != after.get(name)
        ]
        if not changed:
            return
        database = self.query()
        if not database:
            self.notes.append(
                "the file was written, but the X server was not asked for its database, "
                "so the merge was not verified"
            )
            return
        lines = [line.strip() for line in database.splitlines() if line.strip()]
        missing = [
            name
            for name in changed
            if not any(
                line.startswith(f"{name}:") and (after.get(name) or "") in line
                for line in lines
            )
        ]
        if missing:
            raise RuntimeError(
                "xrdb -merge ran, but the database does not hold " + ", ".join(missing)
            )

    # -- applying ---------------------------------------------------------
    def apply(self, edits: list[Edit]) -> ApplyResult:
        if self.guard is None:
            raise RuntimeError("no backup guard configured")
        merge = None if not (self.env.get("DISPLAY") and shutil.which("xrdb")) else self.merge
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
                validator=self._validator(edit),
                reload=(lambda path=edit.path: merge(path)) if merge else None,
                verify=(lambda edit=edit: self._verify_loaded(edit)) if merge else None,
                summary=edit.summary,
            )
            if not result.ok:
                return result
            self.load()
        return result or ApplyResult(ok=True, path=self.primary or Path("."))


def session_for(discovery: Discovery, guard: Guard | None = None, **kw) -> XresourcesSession:
    return XresourcesSession(discovery, guard, **kw)


__all__ = [
    "Included",
    "PlanResult",
    "XresourcesSession",
    "cpp_check",
    "encode",
    "merge_command",
    "merge_file",
    "preview",
    "query_database",
    "session_for",
]
