"""An alacritty config as a session: read it, follow its imports, stage, check.

Two things about alacritty shape this module.

**Imports.** A config may pull in other files with ``import = [...]`` (under
``[general]`` since 0.14; the root key is still read). alacritty's own comment in
``alacritty/src/config/mod.rs`` is the rule followed here: imports are loaded in
order, skipping missing files, with the importing file loaded last, and a field
already present in a previous import is replaced. So the file that *decides* a
value is the importing file first, then the imports in reverse order, and an
edit goes to that file rather than to whichever file mentions the key first.
Relative imports resolve against the config file's own directory, ``~/`` against
the home directory, and nesting stops at alacritty's own limit of 5.

**The gate.** alacritty has no validator flag. Worse, it does not fail on a bad
config: ``config::load`` is

    config_path.as_ref().and_then(|path| load_from(path).ok())
        .unwrap_or_else(UiConfig::default)

so an invalid file is logged as ``Unable to load config ...`` and alacritty starts
with its defaults, exit status 0. The gate here therefore runs the real binary on
the candidate and reads its own error line; the exit code proves nothing. When
alacritty is not installed the session says so instead of claiming a check it did
not run.

Everything written goes through ``apply_change``: validate, ``.bak``, atomic
write, one commit, then the probe, and the previous bytes back if the probe
refuses the file.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ..config import fonts as font_gate
from ..config.apply import ApplyResult, apply_change, preview
from ..config.backup import Guard
from ..config.paths import Discovery
from ..config.state import FileState, capture
from ..parsers.toml import TomlDocument, decode, parse_toml, quote
from ..schema import alacritty as schema
from ..schema.model import BOOL, COLOR, ENUM, FLOAT, FONT, INT, validate as validate_setting
from .i3 import Edit, Validation

# alacritty/src/config/mod.rs: pub const IMPORT_RECURSION_LIMIT: usize = 5;
IMPORT_RECURSION_LIMIT = 5

IMPORT_KEYS: tuple[tuple[str, ...], ...] = ((), ("general",))


@dataclass(frozen=True)
class Imported:
    """One ``import = [...]`` entry, and what it resolved to."""

    source: Path
    written: str
    resolved: Path
    exists: bool
    loaded: bool


@dataclass(frozen=True)
class Probe:
    """What alacritty said about a config file."""

    ran: bool
    ok: bool | None
    detail: str
    warnings: tuple[str, ...] = ()


@dataclass
class PlanResult:
    """Edits to write, and the changes that will not land with the reason why."""

    edits: list[Edit] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return any(edit.changed for edit in self.edits)


def encode(setting, value: str) -> str:
    """A value as TOML writes it for this key."""
    text = value.strip()
    if setting.kind == BOOL:
        return "true" if text.lower() in ("yes", "true", "1", "on", "enable") else "false"
    if setting.kind in (INT, FLOAT):
        return text
    return quote(text)


def probe_config(
    path: str | Path,
    *,
    binary: str = "alacritty",
    runner=None,
    timeout: float = 20.0,
    env: dict[str, str] | None = None,
    xvfb: str | None = None,
) -> Probe:
    """Run alacritty on a config file and report what it said about it.

    The exit status is not evidence: alacritty falls back to its defaults on a
    config error and exits 0. Its own error line is the evidence, and that is
    what this reads. ``runner``, ``binary`` and ``xvfb`` exist for the tests.
    """
    exe = binary if os.sep in str(binary) else shutil.which(binary)
    if not exe:
        return Probe(False, None, "alacritty is not installed, so its own check did not run")
    environment = dict(os.environ if env is None else env)
    prefix: list[str] = []
    if not environment.get("DISPLAY"):
        xvfb_bin = xvfb if xvfb is not None else shutil.which("xvfb-run")
        if not xvfb_bin:
            return Probe(
                False,
                None,
                "there is no display and no xvfb-run, so alacritty could not be started to check the file",
            )
        prefix = [xvfb_bin, "-a", "--server-args=-screen 0 800x600x24"]
    command = [exe, "--config-file", str(path), "-e", "/bin/true"]
    run = runner or subprocess.run
    try:
        proc = run(
            prefix + command,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=environment,
        )
    except subprocess.TimeoutExpired:
        return Probe(True, None, f"alacritty did not exit within {timeout:g}s, so the check was inconclusive")
    except OSError as error:
        return Probe(False, None, f"alacritty could not be started: {error}")

    output = f"{proc.stderr or ''}\n{proc.stdout or ''}"
    errors = [
        line.strip()
        for line in output.splitlines()
        if "Unable to load config" in line or "Config error" in line
    ]
    warnings = tuple(
        line.strip()
        for line in output.splitlines()
        if "Unused config key" in line or "Config import not found" in line
    )
    if errors:
        return Probe(True, False, errors[0], warnings)
    return Probe(True, True, "alacritty read the file without reporting an error", warnings)


def _import_values(doc: TomlDocument) -> list[str]:
    """The import list as written, from ``[general] import`` or the root key."""
    for table in IMPORT_KEYS:
        raw = doc.get(table, "import")
        if raw is None:
            continue
        text = raw.strip()
        if not (text.startswith("[") and text.endswith("]")):
            continue
        body = text[1:-1]
        items: list[str] = []
        current = ""
        quote_char = ""
        for ch in body:
            if quote_char:
                if ch == quote_char:
                    quote_char = ""
                else:
                    current += ch
                continue
            if ch in "\"'":
                quote_char = ch
                continue
            if ch == ",":
                if current.strip():
                    items.append(current.strip())
                current = ""
                continue
            current += ch
        if current.strip():
            items.append(current.strip())
        return items
    return []


def resolve_import(source: Path, written: str, home: Path) -> Path:
    """``~/x`` against home, a relative path against the config's own directory."""
    text = written.strip()
    if text.startswith("~/"):
        return home / text[2:]
    target = Path(text)
    if target.is_absolute():
        return target
    return source.parent / target


class AlacrittySession:
    tool = "alacritty"

    def __init__(
        self,
        discovery: Discovery,
        guard: Guard | None = None,
        *,
        probe=None,
        fonts=None,
        home: str | Path | None = None,
        env: dict[str, str] | None = None,
        binary: str = "alacritty",
    ) -> None:
        self.discovery = discovery
        self.guard = guard
        self.env = dict(os.environ if env is None else env)
        self.home = Path(home) if home is not None else Path(self.env.get("HOME") or Path.home())
        self.binary = binary
        self.probe = probe or (lambda path: probe_config(path, binary=binary, env=self.env))
        self.fonts = fonts or font_gate.check
        self.docs: dict[Path, TomlDocument] = {}
        self.states: dict[Path, FileState | None] = {}
        self.paths: list[Path] = []
        self.imports: list[Imported] = []
        self.notes: list[str] = []
        self.probe_notes: list[str] = []
        self.load()

    # -- loading ----------------------------------------------------------
    def load(self) -> None:
        self.docs = {}
        self.states = {}
        self.paths = []
        self.imports = []
        self.notes = []
        primary = self.discovery.primary
        if primary is None:
            self.notes.append("there is no alacritty config to read")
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
            self.docs[path] = parse_toml(text, "alacritty")
            self.states[path] = capture(path)
            self.paths.append(path)
            if depth >= IMPORT_RECURSION_LIMIT:
                self.notes.append(
                    f"{path.name}: imports are followed {IMPORT_RECURSION_LIMIT} deep, "
                    "which is alacritty's own limit, so anything deeper is not shown"
                )
                continue
            for written in _import_values(self.docs[path]):
                resolved = resolve_import(path, written, self.home)
                self.imports.append(
                    Imported(path, written, resolved, resolved.is_file(), False)
                )
                if resolved.is_file():
                    queue.append((resolved, depth + 1))
                else:
                    self.notes.append(
                        f"import {written!r} in {path.name} is not there; alacritty skips a missing import"
                    )
        self.imports = [
            Imported(item.source, item.written, item.resolved, item.exists, item.resolved in self.docs)
            for item in self.imports
        ]

    @property
    def primary(self) -> Path | None:
        return self.discovery.primary

    def text(self, path: Path | None = None) -> str:
        target = path or self.primary
        if target is None or target not in self.docs:
            raise KeyError("no alacritty config is loaded")
        return self.docs[target].render()

    def files(self) -> list[Path]:
        return list(self.paths)

    def import_chain(self) -> list[Imported]:
        return list(self.imports)

    # -- reading ----------------------------------------------------------
    def _order(self) -> list[Path]:
        """Highest precedence first: the importing file, then imports backwards."""
        primary = self.primary
        rest = [path for path in self.paths if path != primary]
        return ([primary] if primary in self.docs else []) + list(reversed(rest))

    def _locate(self, doc: TomlDocument, setting) -> tuple[str, tuple[str, ...], str, str | None]:
        """Where this key lives in *this* file, in the shape the file already uses.

        TOML lets alacritty's inline tables be written as a section instead:
        ``cursor.style = { shape = "Beam" }`` and ``[cursor.style]`` with
        ``shape = "Beam"`` under it are the same value. The app edits whichever
        shape the file has, and writes the inline form when the file has
        neither, because that is the shape alacritty(5) documents.
        """
        table, key, member = schema.placement(setting)
        if member is None:
            return "key", table, key, None
        if doc.find(table, key) is not None:
            return "member", table, key, member
        section = table + (key,)
        if doc.find(section, member) is not None:
            return "key", section, member, None
        return "member", table, key, member

    def _read(self, doc: TomlDocument, setting) -> str | None:
        shape, table, key, member = self._locate(doc, setting)
        if shape == "member":
            return doc.get_member(table, key, member or "")
        return doc.get(table, key)

    def source(self, setting) -> Path | None:
        for path in self._order():
            if self._read(self.docs[path], setting) is not None:
                return path
        return None

    def value(self, setting) -> str | None:
        for path in self._order():
            found = self._read(self.docs[path], setting)
            if found is not None:
                return found
        return None

    def values(self) -> dict[str, str | None]:
        return {setting.name: self.value(setting) for setting in schema.KEYS}

    def unknown_keys(self) -> list[tuple[Path, str]]:
        """Keys in the loaded files that this app's schema does not know."""
        out: list[tuple[Path, str]] = []
        for path in self._order():
            for entry in self.docs[path].entries():
                if entry.key in ("import", "general.import"):
                    continue
                if schema.setting_for(entry.key) is None:
                    out.append((path, entry.key))
        return out

    def live_reload(self) -> bool | None:
        """What general.live_config_reload says, or None when it is not set."""
        for path in self._order():
            found = self.docs[path].get(("general",), "live_config_reload")
            if found is not None:
                return found.strip().lower() in ("true", "yes", "1", "on")
        return None

    # -- planning ---------------------------------------------------------
    def plan_changes(self, changes: dict[str, str]) -> PlanResult:
        """Stage values, each in the file that decides it. Reads, writes nothing."""
        result = PlanResult()
        per_file: dict[Path, list] = {}
        for dotted, value in changes.items():
            setting = schema.setting_for(dotted)
            if setting is None:
                raise KeyError(f"{dotted} is not an alacritty key this app knows")
            problem = validate_setting(setting, value)
            if problem:
                raise ValueError(problem)
            if setting.kind == FONT:
                status = self.fonts(value)
                if not status.installed:
                    result.skipped.append((dotted, status.note))
                    continue
            target = self.source(setting) or self.primary
            if target is None:
                result.skipped.append((dotted, "there is no alacritty config to write to"))
                continue
            per_file.setdefault(target, []).append((setting, value))

        for path, wanted in per_file.items():
            doc = self.docs[path]
            for setting, value in wanted:
                shape, table, key, member = self._locate(doc, setting)
                encoded = encode(setting, value)
                if shape == "member":
                    doc = doc.set_member(table, key, member or "", encoded)
                else:
                    doc = doc.set(table, key, encoded)
            after = doc.render()
            if after == self.text(path):
                continue
            names = ", ".join(setting.name for setting, _value in wanted)
            result.edits.append(
                Edit(
                    path,
                    self.text(path),
                    after,
                    f"alacritty: {names}",
                    self.states.get(path),
                )
            )
        return result

    def plan_import(self, written: str) -> Edit:
        """One more ``import`` entry, on the list the file already has."""
        primary = self.primary
        if primary is None:
            raise ValueError("there is no alacritty config to edit")
        value = written.strip()
        if not value:
            raise ValueError("an import needs a path")
        if value in _import_values(self.docs[primary]):
            raise ValueError(f"the file already imports {value}")
        doc = self.docs[primary]
        table = ("general",) if doc.find(("general",), "import") is not None else ()
        current = doc.get(table, "import") or "[]"
        body = current.strip()
        if body.endswith("]"):
            inside = body[1:-1].strip()
            joined = f"{inside}, {quote(value)}" if inside else quote(value)
            new = f"[{joined}]"
        else:  # pragma: no cover - a malformed list is left to the gate
            new = f"[{quote(value)}]"
        after = doc.set(table, "import", new).render()
        return Edit(
            primary,
            self.text(primary),
            after,
            f"alacritty: an import of {value}",
            self.states.get(primary),
        )

    # -- checking ---------------------------------------------------------
    def validate_edit(self, edit: Edit) -> Validation:
        warnings: list[str] = []
        document = parse_toml(edit.after, "alacritty")
        for entry in document.entries():
            setting = schema.setting_for(entry.key)
            if setting is None:
                continue
            problem = validate_setting(setting, entry.value)
            if problem:
                return Validation(False, "schema", problem)
        if self.imports:
            missing = [item.written for item in self.imports if not item.exists]
            if missing:
                warnings.append(
                    "alacritty skips an import that is not there: " + ", ".join(missing)
                )
        return Validation(
            True,
            "schema, then alacritty itself",
            "checked every alacritty key in the file against the values alacritty(5) "
            "documents; alacritty is then run on the written file and the previous "
            "bytes are put back if it reports a config error",
            tuple(warnings),
        )

    def _validator(self, edit: Edit):
        def check(data: bytes) -> None:
            document = parse_toml(data.decode("utf-8", "surrogateescape"), "alacritty")
            for entry in document.entries():
                setting = schema.setting_for(entry.key)
                if setting is None:
                    continue
                problem = validate_setting(setting, entry.value)
                if problem:
                    raise ValueError(problem)

        return check

    def probe_file(self, path: Path) -> Probe:
        return self.probe(path)

    def _verify_written(self, edit: Edit) -> None:
        result = self.probe(edit.path)
        if result.ok is False:
            raise RuntimeError(result.detail)
        if not result.ran:
            self.probe_notes.append(
                f"alacritty was not run on {edit.path.name}: {result.detail}"
            )

    # -- applying ---------------------------------------------------------
    def apply(self, edits: list[Edit]) -> ApplyResult:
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
                validator=self._validator(edit),
                verify=lambda edit=edit: self._verify_written(edit),
                summary=edit.summary,
            )
            if not result.ok:
                return result
            self.load()
        return result or ApplyResult(ok=True, path=self.primary or Path("."))


def session_for(discovery: Discovery, guard: Guard | None = None, **kw) -> AlacrittySession:
    return AlacrittySession(discovery, guard, **kw)


def decode_setting(setting, raw: str) -> str:
    """A value as it reads on the page (TOML strings lose their quotes)."""
    return decode(raw)


__all__ = [
    "AlacrittySession",
    "IMPORT_RECURSION_LIMIT",
    "Imported",
    "PlanResult",
    "Probe",
    "decode_setting",
    "encode",
    "preview",
    "probe_config",
    "resolve_import",
    "session_for",
]
