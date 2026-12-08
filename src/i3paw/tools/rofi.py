"""rofi's config and themes as a session: read, stage, check with rofi, apply.

Three things about rofi shape this module, and each one is a place where a
plausible implementation would be wrong:

1. **``@theme`` discards.** rofi's parser throws away everything parsed before a
   ``@theme`` line (``lexer/theme-parser.y``, ``t_entry_list_included: ...
   T_RESET_THEME t_entry_list``). So in a ``config.rasi`` that reads

       configuration { ... }
       @theme "gruvbox"
       window { width: 40em; }

   the ``window`` block is in effect and a ``window`` block written above
   ``@theme`` is dead text. :meth:`RofiSession.owner` follows the parse order and
   :meth:`RofiSession.stale_reason` says when a value in the file has no effect.

2. **Nothing is live.** rofi runs per invocation: there is no daemon to reload
   and no value to read back from a running process. Apply writes the file, and
   the next launch reads it. This module therefore has no ``reload``, and says
   so instead of pretending.

3. **The gate is real but narrow.** ``rofi -rasi-validate FILE`` parses the file
   *and* every import, resolves ``var()`` links, and exits non-zero when it has
   any error **or any warning** (``source/rofi.c``, ``rofi_theme_rasi_validate``).
   It is called before display setup, so it needs no X display. What it cannot
   catch is anything that parses: rofi stores properties it does not know, so a
   misspelled property name or a value a widget ignores validates cleanly. That
   is what :mod:`i3paw.schema.rofi` is for, and the limit is stated in
   :meth:`RofiSession.gate_note`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .. import parsers
from ..config.apply import ApplyResult, apply_change, preview
from ..config.backup import Guard
from ..config.paths import Discovery, xdg_config_dirs, xdg_config_home, xdg_data_home
from ..config.state import FileState, capture
from ..parsers import rasi
from ..presets.adapter import (
    AdapterBase,
    Availability,
    Change,
    Plan,
    PresetError,
    Row,
    Skip,
    Written,
)
from ..schema import rofi as schema
from ..tools.i3 import Edit, Validation

#: rofi's theme file extensions, in the order it tries them
#: (``lexer/theme-lexer.l``: ``rasi_theme_file_extensions``).
EXTENSIONS = (".rasi", ".rasinc")

#: How deep an import chain is followed before it is called a loop.
MAX_DEPTH = 12


# -- where rofi keeps its files ---------------------------------------------


def candidates(env: dict[str, str] | None = None, home: str | None = None) -> list[Path]:
    """The paths rofi looks at for its config, in rofi's own order.

    rofi builds ``$XDG_CONFIG_HOME/rofi/config.rasi`` when ``-config`` is not
    given (``source/rofi.c``, ``if (find_arg("-config") < 0)``), and it reads a
    separate system-wide file from ``$XDG_CONFIG_DIRS`` (rofi(1), CONFIGURATION).
    Only the user's own file is edited here; the system one is reported.
    """
    out = [xdg_config_home(env, home) / "rofi" / "config.rasi"]
    out.extend(directory / "rofi" / "config.rasi" for directory in xdg_config_dirs(env))
    return out


def theme_dirs(env: dict[str, str] | None = None, home: str | None = None) -> list[Path]:
    """Where rofi resolves a theme *name*, in rofi's own order (helper.c)."""
    config_home = xdg_config_home(env, home)
    return [
        config_home / "rofi" / "themes",
        config_home / "rofi",
        xdg_data_home(env, home) / "rofi" / "themes",
        Path("/usr/share/rofi/themes"),
        Path("/usr/local/share/rofi/themes"),
    ]


def resolve_theme(
    name: str,
    *,
    base_dir: Path | None = None,
    env: dict[str, str] | None = None,
    home: str | None = None,
) -> Path | None:
    """Find the file an ``@import`` or ``@theme`` names, the way rofi does.

    Order, from rofi-theme(5) "Multiple file handling": an absolute or ``~`` path
    as given, then the directory of the file that did the importing, then the
    config's theme directories. A name with no extension is tried with ``.rasi``
    and then ``.rasinc``.
    """
    text = name.strip()
    if not text:
        return None
    if text.startswith("~"):
        text = os.path.expanduser(text)
    path = Path(text)
    names = [path]
    if path.suffix not in EXTENSIONS:
        names = [path.with_name(path.name + ext) for ext in EXTENSIONS] + [path]
    if path.is_absolute():
        for candidate in names:
            if candidate.is_file():
                return candidate
        return None
    search = ([base_dir] if base_dir is not None else []) + theme_dirs(env, home)
    for directory in search:
        for candidate in names:
            target = directory / candidate
            if target.is_file():
                return target
    return None


def discover_rofi(
    *,
    env: dict[str, str] | None = None,
    home: str | None = None,
    overrides: dict[str, str] | None = None,
) -> Discovery:
    """The user's ``config.rasi`` plus every theme it imports, in parse order."""
    notes: list[str] = []
    cands = candidates(env, home)
    override = (overrides or {}).get("rofi")
    primary: Path | None = None
    if override:
        primary = Path(os.path.expanduser(override))
        notes.append("path set by hand in the app settings")
    else:
        for candidate in cands:
            if candidate.is_file():
                primary = candidate
                break
        if primary is None:
            primary = cands[0]

    if not primary.is_file():
        notes.append("no config.rasi found; rofi is running on its defaults")
        return Discovery("rofi", primary, False, cands, [], notes)

    files: list[Path] = [primary]
    docs = {primary: parsers.rasi.parse(primary.read_text(encoding="utf-8", errors="surrogateescape"))}
    queue = [primary]
    depth = 0
    while queue and depth < MAX_DEPTH:
        depth += 1
        next_queue: list[Path] = []
        for path in queue:
            doc = docs.get(path)
            if doc is None:
                continue
            for statement in doc.statements():
                if not statement.target:
                    continue
                target = resolve_theme(
                    statement.name, base_dir=path.parent, env=env, home=home
                )
                if target is None:
                    if not statement.optional:
                        notes.append(
                            f"{path.name}: {statement.head} {statement.name!r} was not found"
                        )
                    continue
                if target in files:
                    continue
                files.append(target)
                next_queue.append(target)
                docs[target] = parsers.rasi.parse(
                    target.read_text(encoding="utf-8", errors="surrogateescape")
                )
        queue = next_queue
    return Discovery("rofi", primary, True, cands, files, notes)


# -- the fonts a theme names ------------------------------------------------


SIZE_WORDS = {"regular", "bold", "italic", "oblique", "light", "medium", "semibold",
              "semi-bold", "extrabold", "extra-bold", "black", "thin", "condensed",
              "expanded", "book", "roman"}


def font_family(value: str) -> str | None:
    """The family a rasi font value names: ``"JetBrains Mono 11"`` -> ``JetBrains Mono``."""
    text = value.strip().strip("\"'").strip()
    if not text:
        return None
    parts = text.split()
    while parts and (parts[-1].replace(".", "", 1).isdigit() or parts[-1].casefold() in SIZE_WORDS):
        parts.pop()
    family = " ".join(parts).strip()
    return family or None


def installed_families(*, runner=None) -> set[str] | None:
    """Every family fontconfig knows, or None when fc-list is not installed.

    ``fc-match`` is deliberately not the question asked here: it always answers,
    falling back to another family when the one asked for is missing, which is
    exactly the silent substitution this app must not make.
    """
    exe = shutil.which("fc-list")
    if exe is None:
        return None
    run = runner or (
        lambda args: subprocess.run(args, capture_output=True, text=True, timeout=30).stdout
    )
    try:
        out = run([exe, "-f", "%{family}\n"])
    except (OSError, subprocess.SubprocessError):
        return None
    families: set[str] = set()
    for line in (out or "").splitlines():
        for name in line.split(","):
            name = name.strip()
            if name:
                families.add(name.casefold())
    return families


def font_installed(family: str | None, *, families=None, runner=None) -> bool | None:
    """True, False, or None when fontconfig is not there to ask."""
    if not family:
        return None
    known = families if families is not None else installed_families(runner=runner)
    if known is None:
        return None
    return family.casefold() in known


# -- rofi itself ------------------------------------------------------------


class GateUnavailable(RuntimeError):
    """rofi is not installed, so its own check cannot run."""


class RofiRefused(RuntimeError):
    """rofi parsed the candidate and said no."""


def rofi_binary() -> str | None:
    return shutil.which("rofi")


def rofi_version(binary: str | None = None) -> str | None:
    exe = binary or rofi_binary()
    if exe is None:
        return None
    try:
        result = subprocess.run([exe, "-v"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    for line in (result.stdout or "").splitlines():
        if line.lower().startswith("version:"):
            return line.split(":", 1)[1].strip()
    return None


def check_with_rofi(path: Path, data: bytes, *, binary: str | None = None) -> str:
    """Run ``rofi -rasi-validate`` on the candidate and return its complaints.

    The probe file is written **beside** the file it stands in for, because an
    import is resolved relative to the importing file's directory first
    (``source/helper.c``, ``helper_get_theme_path``); a probe in ``/tmp`` would
    fail to find ``@import "themes/x.rasi"`` and reject a config that is fine.
    """
    exe = binary or rofi_binary()
    if exe is None:
        raise GateUnavailable("rofi is not installed")
    handle = tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=".i3paw-probe-", suffix=".rasi", delete=False
    )
    probe = Path(handle.name)
    try:
        handle.write(data)
        handle.close()
        result = subprocess.run(
            [exe, "-rasi-validate", str(probe)],
            capture_output=True,
            text=True,
            timeout=60,
        )
    finally:
        try:
            probe.unlink()
        except OSError:
            pass
    message = ((result.stderr or "") + (result.stdout or "")).strip()
    if result.returncode != 0:
        raise RofiRefused(message or f"rofi refused the file (exit {result.returncode})")
    return message


# -- the session ------------------------------------------------------------


def _unquote(text: str) -> str:
    value = text.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _find(nodes, selector: str, prop: str) -> tuple[rasi.Declaration | None, bool]:
    """The declaration for (selector, prop) in these nodes, and whether it survives.

    ``@theme`` resets the theme, so a declaration *above* the last one is in the
    file and has no effect; one below it is in effect.
    """
    wanted = " ".join(selector.split())
    theme_at = None
    for index, node in enumerate(nodes):
        if isinstance(node, rasi.Statement) and node.kind == "theme":
            theme_at = index
    after: rasi.Declaration | None = None
    before: rasi.Declaration | None = None
    for index, node in enumerate(nodes):
        if not isinstance(node, rasi.Section) or node.name != wanted:
            continue
        for child in node.body:
            if isinstance(child, rasi.Declaration) and child.key == prop:
                if theme_at is not None and index < theme_at:
                    before = child
                else:
                    after = child
    if after is not None:
        return after, True
    return before, False


#: "look for rofi yourself", as opposed to "there is no rofi here".
AUTO = object()


class RofiSession:
    """The rofi config and its themes, as something the app can plan changes on."""

    tool = "rofi"

    def __init__(
        self,
        discovery: Discovery,
        guard: Guard | None = None,
        *,
        binary=AUTO,
        gate=None,
        families=None,
        env: dict[str, str] | None = None,
        home: str | None = None,
    ) -> None:
        self.discovery = discovery
        # The environment the files were discovered in, so an import resolves to
        # the same place it did during discovery instead of to this process's
        # $HOME.
        self.env = env
        self.home = home
        self.guard = guard
        # ``binary=None`` means "rofi is not here", which is what a test wants to
        # say out loud; the default looks for it.
        self.binary = rofi_binary() if binary is AUTO else binary
        self.gate = gate or check_with_rofi
        self.families = families
        self.paths: list[Path] = list(discovery.files)
        self.docs: dict[Path, rasi.RasiDocument] = {}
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
            self.docs[path] = parsers.rasi.parse(text)
            self.states[path] = capture(path)

    @property
    def primary(self) -> Path | None:
        return self.discovery.primary

    def files(self) -> list[Path]:
        primary = self.primary
        return ([primary] if primary in self.docs else []) + [
            path for path in self.docs if path != primary
        ]

    def text(self, path: Path | None = None) -> str:
        doc = self.docs.get(path or self.primary)
        if doc is None:
            raise KeyError("no rofi config is loaded")
        return doc.render()

    # -- the parse order rofi actually uses -------------------------------
    def _resolve(self, statement: rasi.Statement, from_path: Path) -> Path | None:
        return resolve_theme(
            statement.name, base_dir=from_path.parent, env=self.env, home=self.home
        )

    def sequence(self) -> list[tuple[Path, str, rasi.Declaration]]:
        """Every declaration rofi keeps, in the order it parses them."""
        out: list[tuple[Path, str, rasi.Declaration]] = []
        if self.primary is not None:
            self._walk(self.primary, out, ())
        return out

    def _walk(
        self,
        path: Path,
        out: list[tuple[Path, str, rasi.Declaration]],
        stack: tuple[Path, ...],
    ) -> None:
        if path in stack or len(stack) > MAX_DEPTH:
            return
        doc = self.docs.get(path)
        if doc is None:
            return
        for node in doc.nodes:
            if isinstance(node, rasi.Statement):
                if not node.target:
                    continue
                target = self._resolve(node, path)
                if node.kind == "theme":
                    out.clear()
                if target is not None:
                    self._walk(target, out, stack + (path,))
            elif isinstance(node, rasi.Section):
                for child in node.body:
                    if isinstance(child, rasi.Declaration):
                        out.append((path, node.name, child))

    def owner(self, selector: str, prop: str) -> tuple[Path, rasi.Declaration] | None:
        """The declaration that decides this value today."""
        wanted = " ".join(selector.split())
        found = None
        for path, name, declaration in self.sequence():
            if name == wanted and declaration.key == prop:
                found = (path, declaration)
        return found

    def raw(self, selector: str, prop: str) -> str | None:
        """The value rofi ends up with, without the quotes a file may use."""
        found = self.owner(selector, prop)
        return None if found is None else _unquote(found[1].value)

    def value_in_file(self, path: Path, selector: str, prop: str) -> str | None:
        """The value in one named file, whether or not it is in effect."""
        doc = self.docs.get(path)
        if doc is None:
            return None
        wanted = " ".join(selector.split())
        found = None
        for node in doc.sections():
            if node.name != wanted:
                continue
            for child in node.declarations():
                if child.key == prop:
                    found = child
        return None if found is None else _unquote(found.value)

    def stale_reason(self, selector: str, prop: str) -> str:
        """Why a value that is in the file has no effect, or an empty string."""
        if self.owner(selector, prop) is not None:
            return ""
        wanted = " ".join(selector.split())
        for path in self.files():
            doc = self.docs[path]
            if any(
                node.name == wanted and any(child.key == prop for child in node.declarations())
                for node in doc.sections()
            ):
                if doc.last_theme_index() is not None:
                    return (
                        f"written in {path.name} above @theme, which resets the theme: "
                        "rofi throws it away"
                    )
                return f"written in {path.name}, which rofi does not read"
        return ""

    def declared_anywhere(self, selector: str, prop: str) -> bool:
        wanted = " ".join(selector.split())
        for path in self.files():
            for node in self.docs[path].sections():
                if node.name == wanted and any(child.key == prop for child in node.declarations()):
                    return True
        return False

    # -- what the files say -----------------------------------------------
    def configuration(self) -> dict[str, str]:
        """``configuration { ... }`` from the user's own file: rofi's behaviour."""
        out: dict[str, str] = {}
        primary = self.primary
        if primary is None or primary not in self.docs:
            return out
        for node in self.docs[primary].sections():
            if node.name != "configuration":
                continue
            for child in node.declarations():
                out[child.key] = _unquote(child.value)
        return out

    def modi(self) -> str | None:
        return self.configuration().get("modi")

    def selectors(self) -> list[str]:
        """Every widget selector the loaded files set, in file order."""
        out: list[str] = []
        for _path, name, _declaration in self.sequence():
            if name not in out and name not in schema.NOT_WIDGETS:
                out.append(name)
        return out

    def unknown_properties(self) -> list[tuple[str, str]]:
        """(selector, property) pairs in the files that rofi will not read as written.

        Only widget sections are reported: ``*`` holds the theme's variables by
        design, and ``configuration`` holds rofi's behaviour, so a key in either
        one is not a mistake.
        """
        out: list[tuple[str, str]] = []
        for path in self.files():
            for node in self.docs[path].sections():
                if node.name in schema.NOT_WIDGETS or node.name.startswith("@"):
                    continue
                if schema.widget(node.name) is None:
                    out.append((node.name, ""))
                    continue
                for child in node.declarations():
                    if not schema.known_property(node.name, child.key):
                        pair = (node.name, child.key)
                        if pair not in out:
                            out.append(pair)
        return out

    def duplicates(self) -> list[tuple[Path, str, str]]:
        out: list[tuple[Path, str, str]] = []
        for path in self.files():
            for selector, prop in self.docs[path].duplicate_properties():
                out.append((path, selector, prop))
        return out

    def fonts(self) -> list[tuple[str, str, bool | None]]:
        """(selector, family, installed) for every font the files set."""
        out: list[tuple[str, str, bool | None]] = []
        seen: set[str] = set()
        for _path, selector, declaration in self.sequence():
            if declaration.key != "font":
                continue
            family = font_family(_unquote(declaration.value))
            if not family or family in seen:
                continue
            seen.add(family)
            out.append((selector, family, font_installed(family, families=self.families)))
        return out

    def missing_fonts(self) -> list[str]:
        return [family for _selector, family, ok in self.fonts() if ok is False]

    # -- planning ---------------------------------------------------------
    def plan_changes(self, changes: list[tuple[str, str, str]]) -> list[Edit]:
        """One edit per file, for (selector, property, value) triples."""
        primary = self.primary
        if primary is None or primary not in self.docs:
            raise ValueError("there is no config.rasi to edit")
        grouped: dict[Path, list[tuple[str, str, str]]] = {}
        for selector, prop, value in changes:
            if schema.setting_for(selector, prop) is None:
                raise KeyError(f"rofi reads no {prop} on {selector}")
            problem = schema.validate(selector, prop, value)
            if problem:
                raise ValueError(problem)
            owner = self.owner(selector, prop)
            path = owner[0] if owner is not None else primary
            grouped.setdefault(path, []).append((selector, prop, schema.write_value(selector, prop, value)))

        edits: list[Edit] = []
        for path, items in grouped.items():
            doc = self.docs[path]
            nodes = list(doc.nodes)
            for selector, prop, text in items:
                current, effective = _find(nodes, selector, prop)
                if current is not None and effective:
                    nodes = rasi.set_value_in_nodes(nodes, current, text)
                else:
                    nodes = rasi.add_declaration(nodes, selector, prop, text)
            after = rasi.RasiDocument(doc.text, nodes).render()
            summary = f"{len(items)} rofi setting{'s' if len(items) != 1 else ''} in {path.name}"
            edit = Edit(path, self.text(path), after, summary, self.states.get(path))
            if edit.changed:
                edits.append(edit)
        return edits

    def plan_from_changes(self, changes: list[Change]) -> tuple[list[Edit], list[Skip]]:
        """Adapter-shaped planning: font values that cannot land become skips."""
        wanted: list[tuple[str, str, str]] = []
        skipped: list[Skip] = []
        for change in changes:
            selector = change.section or ""
            if not selector:
                raise PresetError(
                    f"{change.where()}: a rofi entry needs the widget it is set on, "
                    'for example section = "window"'
                )
            if schema.setting_for(selector, change.key) is None:
                raise PresetError(f"{change.where()}: rofi reads no {change.key} on {selector}")
            problem = schema.validate(selector, change.key, change.value)
            if problem:
                raise PresetError(f"{change.where()}: {problem}")
            if change.key == "font":
                family = font_family(change.value)
                state = font_installed(family, families=self.families)
                if state is False:
                    skipped.append(
                        Skip(
                            change,
                            f"{family} is not installed, so the font is left as it is",
                            component="fonts",
                        )
                    )
                    continue
                if state is None:
                    skipped.append(
                        Skip(
                            change,
                            f"fontconfig is not there to check {family}, so the font is left as it is",
                            component="fonts",
                        )
                    )
                    continue
            wanted.append((selector, change.key, change.value))
        return (self.plan_changes(wanted) if wanted else []), skipped

    # -- checking ---------------------------------------------------------
    def gate_note(self) -> str:
        """One sentence about the check, in the words the page shows."""
        if self.binary is None:
            return (
                "rofi is not installed, so its own check cannot run: the file is checked by this "
                "app's rasi parser and its schema only"
            )
        version = rofi_version(self.binary)
        name = f"rofi {version}" if version else "rofi"
        return f"{name} checks every candidate with rofi -rasi-validate before it is written"

    def gate_limits(self) -> str:
        return (
            "rofi -rasi-validate parses the file and its imports and resolves var() links, and it "
            "fails on warnings as well as errors. It cannot catch a property rofi does not read "
            "on that widget, or a value the widget ignores: those parse cleanly and do nothing"
        )

    def validate_edit(self, edit: Edit) -> Validation:
        """This app's check on the candidate, then rofi's own."""
        warnings: list[str] = []
        try:
            doc = parsers.rasi.parse(edit.after)
        except Exception as error:  # noqa: BLE001 - reported, not swallowed
            return Validation(False, "rasi parser", f"the file no longer parses: {error}")

        for node in doc.nodes:
            if isinstance(node, rasi.Trivia):
                continue
            if isinstance(node, rasi.Declaration):
                return Validation(
                    False,
                    "rasi parser",
                    f"{node.name} is outside any section; rofi only reads properties inside one",
                )
            if isinstance(node, rasi.Section):
                if node.name in schema.NOT_WIDGETS or schema.widget(node.name) is None:
                    continue
                for child in node.declarations():
                    setting = schema.setting_for(node.name, child.key)
                    if setting is None:
                        warnings.append(
                            f"[{node.name}] {child.key} is not a property rofi reads on {node.name}"
                        )
                        continue
                    problem = schema.validate(node.name, child.key, _unquote(child.value))
                    if problem:
                        return Validation(False, "schema", f"[{node.name}] {problem}")

        if self.binary is None:
            return Validation(
                True,
                "rasi parser and schema",
                "rofi is not installed, so this is the app's own check: the file parses, every "
                "property sits in a section, and every value has the shape rofi documents",
                tuple(warnings),
            )
        try:
            message = self.gate(edit.path, edit.after.encode("utf-8"), binary=self.binary)
        except RofiRefused as error:
            return Validation(False, "rofi -rasi-validate", str(error), tuple(warnings))
        except (GateUnavailable, OSError, subprocess.SubprocessError) as error:
            return Validation(
                False,
                "rofi -rasi-validate",
                f"the check could not run: {error}",
                tuple(warnings),
            )
        detail = "rofi -rasi-validate accepted the file"
        if message:
            detail += f" with notes: {message}"
        return Validation(True, "rofi -rasi-validate", detail, tuple(warnings))

    # -- applying ---------------------------------------------------------
    def apply_one(self, edit: Edit) -> ApplyResult:
        if self.guard is None:
            raise RuntimeError("no backup guard configured")
        validation = self.validate_edit(edit)
        if not validation.ok:
            return ApplyResult(ok=False, path=edit.path, reason=validation.message)
        validator = None
        if self.binary is not None:
            validator = lambda data: self.gate(edit.path, data, binary=self.binary)  # noqa: E731
        return apply_change(
            edit.path,
            edit.after,
            guard=self.guard,
            expected=edit.state,
            validator=validator,
            summary=edit.summary,
        )

    def apply(self, edits: list[Edit]) -> ApplyResult:
        """Apply every edit; the first failure stops the run and is returned."""
        result: ApplyResult | None = None
        for edit in edits:
            result = self.apply_one(edit)
            if not result.ok:
                return result
            self.load()
        return result or ApplyResult(ok=True, path=self.primary or Path("."))

    def preview(self, edits: list[Edit]) -> str:
        return "\n\n".join(preview(edit) for edit in edits)

    def verify_written(self, plan: Plan) -> None:
        """Read the files back: the value each edit planned is what rofi will read."""
        self.load()
        for edit in plan.edits:
            if not edit.changed:
                continue
            doc = self.docs.get(edit.path)
            if doc is None:
                raise RuntimeError(f"{edit.path} is not there after the write")
            if doc.render() != edit.after:
                raise RuntimeError(f"{edit.path} does not hold what was written")


# -- the preset adapter -----------------------------------------------------


class RofiAdapter(AdapterBase):
    """rofi as a component of a look: one widget's properties at a time.

    A ``[[set]]`` entry for rofi names the widget in ``section`` and the property
    in ``key``::

        [[set]]
        tool = "rofi"
        section = "window"
        key = "width"
        value = "40em"

    A font whose family is not installed is a skip, not an error: the rest of the
    look still applies and that one setting is left exactly as it is.
    """

    id = "rofi"
    label = "The launcher"
    components = ("rofi",)

    def __init__(self, session: RofiSession) -> None:
        self.session = session
        self.written: Written | None = None

    def available(self) -> Availability:
        installed = self.session.binary is not None
        has_config = bool(self.session.primary and self.session.primary.is_file())
        reason = ""
        if not installed:
            reason = (
                "rofi is not installed: nothing can check the theme, and there is no launcher "
                "to draw it"
            )
        elif not has_config:
            reason = (
                f"there is no {self.session.primary.name if self.session.primary else 'config.rasi'} "
                "to edit, and this app will not create one behind your back"
            )
        return Availability(installed=installed, config=has_config, running=None, reason=reason)

    def font_change(self, font):
        """The launcher's font slot: the window block's one font property."""
        from ..presets.adapter import Change, PresetError

        target = font.target.split(".", 1)[1] if "." in font.target else font.target
        if target != "window":
            raise PresetError(f"rofi has no font slot called {target}: it has window")
        current = (self.session.raw("window", "font") or "").strip().strip('"')
        tokens = current.split()
        size = ""
        if tokens and tokens[-1].replace(".", "", 1).isdigit():
            size = tokens.pop()
        family = font.family or " ".join(tokens)
        if not family:
            return None
        if font.size is not None:
            size = str(font.size)
        value = f"{family} {size}".strip()
        return Change("rofi", "font", f'"{value}"', section="window", line=font.line)

    def plan(self, changes) -> Plan:
        edits, skipped = self.session.plan_from_changes(list(changes))
        rows = []
        for change in changes:
            try:
                current = self.session.raw(change.section or "", change.key)
            except Exception:  # noqa: BLE001 - a row without a current value is still a row
                current = None
            rows.append(Row(self.component_for(change), change.key, current, change.value))
        return Plan(adapter=self.id, edits=edits, skipped=skipped, rows=rows)

    def validate(self, plan: Plan) -> None:
        for edit in plan.edits:
            verdict = self.session.validate_edit(edit)
            plan.validations.append(verdict)
            if not verdict.ok:
                raise PresetError(f"{edit.path.name}: {verdict.message}")

    def write(self, plan: Plan) -> Written:
        written = Written(adapter=self.id)
        for edit in plan.edits:
            if not edit.changed:
                continue
            result = self.session.apply_one(edit)
            if not result.ok:
                raise PresetError(f"{edit.path}: {result.reason}")
            written.files.append(edit.path)
            if result.bak is not None:
                written.bak.append(result.bak)
            if result.commit is not None:
                written.commits.append(result.commit)
        self.written = written
        self.session.load()
        return written

    def reload(self) -> None:
        """Nothing to reload: rofi reads its theme when it is launched."""
        return None

    def verify(self, plan: Plan) -> None:
        self.session.verify_written(plan)

    def restore(self, written: Written) -> None:
        guard = self.session.guard
        if guard is None:
            raise RuntimeError("no backup guard configured, so nothing can be put back")
        for path in written.files:
            guard.restore_bak(path, message=f"rollback: {path.name} after a failed preset")
        self.session.load()

    def notes(self) -> tuple[str, ...]:
        return (
            self.session.gate_note(),
            self.session.gate_limits(),
            "rofi runs when it is launched, so there is nothing to reload and no running "
            "process to read the value back from: the change shows on the next launch",
        )


__all__ = [
    "AUTO",
    "GateUnavailable",
    "RofiAdapter",
    "RofiRefused",
    "RofiSession",
    "candidates",
    "check_with_rofi",
    "discover_rofi",
    "font_family",
    "font_installed",
    "installed_families",
    "resolve_theme",
    "rofi_binary",
    "rofi_version",
    "theme_dirs",
]
