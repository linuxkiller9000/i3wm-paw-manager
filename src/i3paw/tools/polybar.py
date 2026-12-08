"""A polybar config as a session: read a bar, stage changes, check, restart.

polybar ships no config validator, so the check here is three things: the file
still parses, the values match what polybar's own parser accepts (colours,
fonts, sizes), and after the write the bar is actually restarted with
``polybar-msg cmd restart`` and looked for. A restart that leaves no polybar
running is treated as a failure and the previous bytes are put back, because a
session without a bar is worse than an old bar.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path

from .. import parsers
from ..config.apply import ApplyResult, apply_change, preview
from ..config.backup import Guard
from ..config.paths import Discovery
from ..config.state import FileState, capture
from ..parsers.ini import IniDocument, KeyLine, RawLine, SectionLine, parse_ini
from ..schema import modules as module_schema
from ..schema import polybar as schema
from ..schema.model import BOOL, COLOR, ENUM, INT, validate as validate_setting
from .i3 import Edit, Validation

COLOUR_OK = ("#",)


@dataclass(frozen=True)
class Include:
    """One include-file or include-directory directive, and what it resolved to.

    ``loaded`` says whether the app is showing the files it points at. Discovery
    follows the directives in the file it picked, so an include inside an
    included file resolves here but is not loaded: the page says so instead of
    pretending the config is complete.
    """

    source: Path  # the file the directive is written in
    key: str  # include-file or include-directory
    written: str  # the value as the file spells it
    resolved: tuple[Path, ...]  # the files it points at, a directory expanded in order
    missing: bool  # the target does not exist
    sections: int  # [section] blocks the resolved files define
    loaded: bool
    cycle: bool = False


def _pids() -> list[int]:
    out: list[int] = []
    proc = Path("/proc")
    if not proc.is_dir():
        return out
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if cmdline and os.path.basename(cmdline[0].decode("utf-8", "replace")) == "polybar":
            out.append(int(entry.name))
    return out


def restart_bar(binary: str = "polybar-msg") -> None:
    """Ask polybar to restart its bars. Raises when it cannot be asked."""
    exe = shutil.which(binary)
    if not exe:
        raise RuntimeError("polybar-msg is not installed")
    proc = subprocess.run([exe, "cmd", "restart"], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or "polybar-msg failed")


class PolybarSession:
    tool = "polybar"

    def __init__(
        self,
        discovery: Discovery,
        guard: Guard | None = None,
        restart=None,
        running=None,
    ) -> None:
        self.discovery = discovery
        self.guard = guard
        self.restart = restart or restart_bar
        self.running = running or (lambda: bool(_pids()))
        self.paths: list[Path] = list(discovery.files)
        self.docs: dict[Path, IniDocument] = {}
        self.states: dict[Path, FileState | None] = {}
        self.load()

    # -- loading ----------------------------------------------------------
    def load(self) -> None:
        """Parse the primary file, then everything it includes, and so on.

        polybar reads an included file as if the directive had been replaced by
        its contents, and an included file may include more, so a session that
        stops at the first level shows a config that is not the one polybar
        reads. The queue is guarded against a file including itself, directly or
        through another file, which polybar refuses to load at all.
        """
        self.docs = {}
        self.states = {}
        queue = list(self.paths)
        while queue:
            path = queue.pop(0)
            if path in self.docs:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="surrogateescape")
            except OSError:
                continue
            doc = parse_ini(text, "polybar", inline_comments=True)
            self.docs[path] = doc
            self.states[path] = capture(path)
            for key, value in _include_directives(doc):
                resolved, _missing = _resolve_include(path, key, value)
                queue.extend(child for child in resolved if child not in self.docs)
        self.paths = list(self.docs)

    @property
    def primary(self) -> Path | None:
        return self.discovery.primary

    def _doc(self, path: Path | None = None) -> IniDocument:
        target = path or self.primary
        if target is None or target not in self.docs:
            raise KeyError("no polybar config is loaded")
        return self.docs[target]

    def text(self, path: Path | None = None) -> str:
        return self._doc(path).render()

    # -- reading ----------------------------------------------------------
    def _ordered(self) -> list[Path]:
        """The primary file first, then everything it includes, in load order."""
        primary = self.primary
        return ([primary] if primary in self.docs else []) + [
            path for path in self.docs if path != primary
        ]

    def _doc_for(self, section: str) -> tuple[Path, IniDocument] | None:
        """The file a section lives in: a module may be defined in an include."""
        for path in self._ordered():
            if section in self.docs[path].sections():
                return path, self.docs[path]
        return None

    def _sections(self, prefix: str) -> list[str]:
        out: list[str] = []
        for path in self._ordered():
            for name in self.docs[path].sections():
                if name.startswith(prefix) and name not in out:
                    out.append(name)
        return out

    def bars(self) -> list[str]:
        return self._sections("bar/")

    def modules(self) -> list[str]:
        return [name.split("/", 1)[1] for name in self._sections("module/")]

    def module_owner(self, name: str) -> Path | None:
        """Which file defines [module/name], or None when no file does."""
        hit = self._doc_for(f"module/{name}")
        return hit[0] if hit else None

    def bar_owner(self, name: str) -> Path | None:
        hit = self._doc_for(f"bar/{name}")
        return hit[0] if hit else None

    def raw(self, section: str, key: str) -> str | None:
        hit = self._doc_for(section)
        if hit is None:
            return None
        found = [e for e in hit[1].entries() if e.section == section and e.key == key]
        return found[-1].value if found else None

    # -- includes ---------------------------------------------------------
    def includes(self) -> list[Include]:
        """Every include directive in every file this session loaded."""
        out: list[Include] = []
        for path in self._ordered():
            for entry in self.docs[path].entries():
                if entry.key not in ("include-file", "include-directory"):
                    continue
                if not entry.value.strip():
                    continue
                out.append(self._include(path, entry.key, entry.value))
        return out

    def _include(self, source: Path, key: str, value: str) -> Include:
        written = value.strip().strip('"')
        resolved, missing = _resolve_include(source, key, value)
        sections = 0
        for path in resolved:
            if path in self.docs:
                sections += len(self.docs[path].sections())
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="surrogateescape")
            except OSError:
                continue
            sections += len(parse_ini(text, "polybar", inline_comments=True).sections())
        return Include(
            source=source,
            key=key,
            written=written,
            resolved=resolved,
            missing=missing,
            sections=sections,
            loaded=bool(resolved) and all(path in self.docs for path in resolved),
            cycle=source in resolved,
        )

    def unloaded_includes(self) -> list[Path]:
        """Files an include points at that this session did not load.

        polybar reads these, so a config whose includes are not loaded is not
        the whole config. Discovery follows the primary file's directives only,
        which is why this can be non-empty.
        """
        seen: list[Path] = []
        for include in self.includes():
            for path in include.resolved:
                if path not in self.docs and path not in seen:
                    seen.append(path)
        return seen

    def source(self, setting, bar: str | None = None) -> str | None:
        """Which section the effective value is written in, following inherit."""
        section = bar or (self.bars()[0] if self.bars() else None)
        seen: set[str] = set()
        while section and section not in seen:
            seen.add(section)
            if self.raw(section, setting.name) is not None:
                return section
            parent = self.raw(section, "inherit")
            section = parent if parent and parent.startswith("bar/") else None
        return None

    def value(self, setting, bar: str | None = None) -> str | None:
        """The value polybar would use, following inherit = bar/other."""
        found = self.source(setting, bar)
        return None if found is None else self.raw(found, setting.name)

    def values(self, bar: str | None = None) -> dict[str, str | None]:
        return {setting.name: self.value(setting, bar) for setting in schema.ALL}

    def module_list(self, key: str, bar: str | None = None) -> list[str]:
        raw = self.value(schema.BY_KEY[key], bar) or ""
        return raw.split()

    # -- modules ----------------------------------------------------------
    def module_type(self, name: str) -> str | None:
        """The value of type = in [module/name]."""
        return self.raw(f"module/{name}", "type")

    def module_values(self, name: str) -> dict[str, str | None]:
        """Every key written in [module/name], as the file spells it."""
        found = module_schema.module_for(self.module_type(name) or "")
        keys = found.keys if found else ()
        return {key: self.raw(f"module/{name}", key) for key in keys}

    def unknown_module_keys(self, name: str) -> list[str]:
        """Keys in the section that the module's own documentation does not list."""
        found = module_schema.module_for(self.module_type(name) or "")
        if found is None:
            return []
        # type is structural, and polybar reads <tag>-foreground, -background,
        # -underline and -padding for any tag the module's format uses, so those
        # are never unknown even when the documentation does not list them.
        cosmetic = ("-foreground", "-background", "-underline", "-padding")
        # include-file and include-directory are file-level keys polybar reads
        # wherever they appear, so a section can hold them without owning them.
        file_level = ("include-file", "include-directory")
        hit = self._doc_for(f"module/{name}")
        if hit is None:
            return []
        return [
            entry.key
            for entry in hit[1].entries()
            if entry.section == f"module/{name}"
            and entry.key != "type"
            and entry.key not in file_level
            # The module's own keys, and the families it reads: menu-1-3 is a
            # menu item, not a typo, even though no page lists that exact key.
            and module_schema.setting_for(found, entry.key) is None
            and not entry.key.endswith(cosmetic)
        ]

    def module_option_count(self, name: str) -> int:
        """How many keys the section actually writes, its type aside."""
        hit = self._doc_for(f"module/{name}")
        if hit is None:
            return 0
        return len(
            [
                entry
                for entry in hit[1].entries()
                if entry.section == f"module/{name}" and entry.key != "type"
            ]
        )

    def references(self, name: str) -> list[str]:
        """The bars that name this module in one of their three lists."""
        out: list[str] = []
        for bar in self.bars():
            for key in ("modules-left", "modules-center", "modules-right"):
                if name in self.module_list(key, bar):
                    out.append(f"[{bar}] {key}")
        return out

    def plan_add_include(self, key: str, written: str) -> Edit:
        """One more include directive, at the end of the file being edited."""
        if key not in ("include-file", "include-directory"):
            raise ValueError(f"{key!r} is not an include directive")
        value = written.strip().strip('"')
        if not value:
            raise ValueError("an include needs a path")
        existing = _include_directives(self._doc())
        if (key, value) in existing:
            raise ValueError(f"the file already has {key} = {value}")
        doc = self._doc()
        nodes = list(doc.nodes)
        if nodes and not (isinstance(nodes[-1], RawLine) and nodes[-1].text.endswith("\n")):
            nodes.append(RawLine("", "\n"))
        nodes.append(RawLine("", f"{key} = {value}\n"))
        after = IniDocument(doc.text, tuple(nodes), tool="polybar").render()
        return Edit(
            self.primary,
            self.text(),
            after,
            f"an include of {value}",
            self.states.get(self.primary),
        )

    def plan_remove_include(self, include: Include) -> Edit:
        """Drop one include directive, leaving the file it named alone."""
        if include.cycle:
            raise ValueError(
                f"{include.source.name} includes itself; take that line out by hand, "
                "because polybar will not load this config at all"
            )
        path = include.source
        if path not in self.docs:
            raise ValueError(f"{path.name} is not loaded, so its includes cannot be edited here")
        doc = self.docs[path]
        kept = [
            node
            for node in doc.nodes
            if not (
                isinstance(node, KeyLine)
                and node.key == include.key
                and node.value.strip().strip('"') == include.written
            )
        ]
        if len(kept) == len(doc.nodes):
            raise ValueError(f"{include.key} = {include.written} is not in {path.name}")
        after = IniDocument(doc.text, tuple(kept), tool="polybar").render()
        return Edit(
            path,
            self.text(path),
            after,
            f"no include of {include.written}",
            self.states.get(path),
        )

    def plan_add_module(self, name: str, type_value: str) -> Edit:
        """A new [module/name] section holding just its type."""
        found = module_schema.module_for(type_value)
        if found is None:
            raise ValueError(f"{type_value!r} is not a module type this app knows")
        if name in self.modules():
            raise ValueError(f"there is already a [module/{name}] section")
        if not name.strip() or "/" in name:
            raise ValueError("a module name cannot be empty or contain /")
        doc = self._doc()
        nodes = list(doc.nodes)
        nodes.append(RawLine("", f"\n[module/{name}]\ntype = {type_value}\n"))
        after = IniDocument(doc.text, tuple(nodes), tool="polybar").render()
        return Edit(self.primary, self.text(), after, f"a new [module/{name}]", self.states.get(self.primary))

    def plan_remove_module(self, name: str) -> Edit:
        """Drop a whole [module/name] section, refusing while a bar still names it."""
        if name not in self.modules():
            raise ValueError(f"there is no [module/{name}] section")
        used = self.references(name)
        if used:
            raise ValueError(
                f"[module/{name}] is still in {' and '.join(used)}; "
                "take it out of the bar first, or the bar will not start"
            )
        path, doc = self._doc_for(f"module/{name}") or (self.primary, self._doc())
        nodes = list(doc.nodes)
        start = _section_index(nodes, f"module/{name}")
        end = len(nodes)
        for index in range(start + 1, len(nodes)):
            if isinstance(nodes[index], SectionLine):
                end = index
                break
        # Take the blank line the section ended with as well, so removing a
        # module does not leave a widening gap behind.
        while end > start and isinstance(nodes[end - 1], RawLine) and nodes[end - 1].text.strip() == "":
            end -= 1
        kept = nodes[:start] + nodes[end:]
        after = IniDocument(doc.text, tuple(kept), tool="polybar").render()
        return Edit(path, self.text(path), after, f"no [module/{name}]", self.states.get(path))

    def plan_module_options(self, name: str, changes: dict[str, str]) -> Edit | None:
        """Change options inside one [module/name] section."""
        if name not in self.modules():
            raise ValueError(f"there is no [module/{name}] section")
        found = module_schema.module_for(self.module_type(name) or "")
        if found is None:
            raise ValueError(f"[module/{name}] has no type this app knows")
        path, doc = self._doc_for(f"module/{name}") or (self.primary, self._doc())
        for key, text in changes.items():
            setting = module_schema.option(found, key)
            if setting is None:
                raise KeyError(f"{key} is not an option of {found.type}")
            problem = validate_setting(setting, text)
            if problem:
                raise ValueError(problem)
        nodes = list(doc.nodes)
        for key, text in changes.items():
            nodes = _set_in_section(nodes, f"module/{name}", module_schema.option(found, key), text)
        after = IniDocument(doc.text, tuple(nodes), tool="polybar").render()
        edit = Edit(path, self.text(path), after,
                    f"{len(changes)} option{'s' if len(changes) != 1 else ''} of [module/{name}]",
                    self.states.get(path))
        return edit if edit.changed else None

    # -- planning ---------------------------------------------------------
    def plan_options(self, changes: dict[str, str], bar: str | None = None) -> Edit | None:
        section = bar or (self.bars()[0] if self.bars() else None)
        if section is None:
            raise ValueError("there is no bar section to edit")
        doc = self._doc()
        for key, text in changes.items():
            setting = schema.BY_KEY.get(key)
            if setting is None:
                raise KeyError(f"{key} is not a polybar bar key this app knows")
            problem = validate_setting(setting, text)
            if problem:
                raise ValueError(problem)
        nodes = list(doc.nodes)
        index = _section_index(nodes, section)
        if index is None:
            raise ValueError(f"section [{section}] is not in this file")
        for key, text in changes.items():
            setting = schema.BY_KEY[key]
            nodes = _set_in_section(nodes, section, setting, text)
        after = IniDocument(doc.text, tuple(nodes), tool="polybar").render()
        edit = Edit(self.primary, self.text(), after, f"{len(changes)} bar key{'s' if len(changes) != 1 else ''}",
                    self.states.get(self.primary))
        return edit if edit.changed else None

    def plan_mixed(
        self,
        *,
        bars: dict[str, dict[str, str]] | None = None,
        modules: dict[str, dict[str, str]] | None = None,
    ) -> list[Edit]:
        """Bar keys and module options together, one edit per file.

        A preset sets both at once, and planning each section on its own would
        give two edits of the same file that each miss the other's change. Each
        section is written into the file that holds it, so an included file is
        edited where it is rather than copied into the root config.
        """
        nodes: dict[Path, list] = {}
        summaries: dict[Path, list[str]] = {}

        def current(path: Path) -> list:
            if path not in nodes:
                nodes[path] = list(self._doc(path).nodes)
            return nodes[path]

        for name, options in (bars or {}).items():
            section = f"bar/{name}"
            hit = self._doc_for(section)
            if hit is None:
                raise ValueError(f"section [{section}] is not in this config")
            path = hit[0]
            for key, text in options.items():
                setting = schema.BY_KEY.get(key)
                if setting is None:
                    raise KeyError(f"{key} is not a polybar bar key this app knows")
                problem = validate_setting(setting, text)
                if problem:
                    raise ValueError(problem)
                nodes[path] = _set_in_section(current(path), section, setting, text)
            summaries.setdefault(path, []).append(
                f"{len(options)} key{'s' if len(options) != 1 else ''} of [{section}]"
            )

        for name, options in (modules or {}).items():
            section = f"module/{name}"
            if name not in self.modules():
                raise ValueError(f"there is no [module/{name}] section")
            found = module_schema.module_for(self.module_type(name) or "")
            if found is None:
                raise ValueError(f"[module/{name}] has no type this app knows")
            hit = self._doc_for(section)
            path = hit[0] if hit else self.primary
            for key, text in options.items():
                setting = module_schema.option(found, key)
                if setting is None:
                    raise KeyError(f"{key} is not an option of {found.type}")
                problem = validate_setting(setting, text)
                if problem:
                    raise ValueError(problem)
                nodes[path] = _set_in_section(current(path), section, setting, text)
            summaries.setdefault(path, []).append(
                f"{len(options)} option{'s' if len(options) != 1 else ''} of [{section}]"
            )

        edits: list[Edit] = []
        for path, node_list in nodes.items():
            after = IniDocument(self._doc(path).text, tuple(node_list), tool="polybar").render()
            edit = Edit(path, self.text(path), after, "; ".join(summaries.get(path, [])),
                        self.states.get(path))
            if edit.changed:
                edits.append(edit)
        return edits

    # -- checking ---------------------------------------------------------
    def validate_edit(self, edit: Edit) -> Validation:
        warnings: list[str] = []
        doc = parse_ini(edit.after, "polybar", inline_comments=True)
        for name in doc.sections():
            if not name.startswith("bar/"):
                continue
            for entry in doc.entries():
                if entry.section != name:
                    continue
                setting = schema.BY_KEY.get(entry.key)
                if setting is None:
                    continue
                problem = validate_setting(setting, entry.value)
                if problem:
                    return Validation(False, "schema", problem)
                if setting.kind == COLOR and not entry.value.strip().startswith("#"):
                    return Validation(False, "schema", f"{entry.key}: expected a colour like #1e1e2e")
                if entry.key.startswith("font-"):
                    problems = schema.font_problems(entry.value)
                    if problems:
                        return Validation(False, "schema", f"{entry.key}: {problems[0]}")
            modules = set(self.modules())
            for key in ("modules-left", "modules-center", "modules-right"):
                for name_ in (self.raw(name, key) or "").split():
                    if name_ and name_ not in modules:
                        warnings.append(f"{name_}: {key} names a module with no [module/{name_}] section")
            ipc = self.value(schema.BY_KEY["enable-ipc"], name) or ""
            if ipc.lower() not in ("true", "yes", "1"):
                warnings.append(
                    f"{name}: enable-ipc is off, so polybar-msg cannot restart this bar"
                )
        for name in doc.sections():
            if not name.startswith("module/"):
                continue
            short = name.split("/", 1)[1]
            for entry in doc.entries():
                if entry.section != name:
                    continue
                if entry.key == "type":
                    if module_schema.module_for(entry.value) is None:
                        warnings.append(
                            f"[{name}]: type {entry.value!r} is not a module this app knows"
                        )
            found = module_schema.module_for(self.module_type(short) or "")
            if found is None:
                continue
            for key in self.unknown_module_keys(short):
                warnings.append(f"[{name}]: {key} is not an option of {found.type}")
            for setting in found.settings:
                literal = self.raw(name, setting.name)
                if literal is None:
                    continue
                problem = validate_setting(setting, literal)
                if problem:
                    return Validation(False, "schema", problem)
                if setting.kind == COLOR and not literal.strip().startswith("#"):
                    return Validation(False, "schema", f"{setting.name}: expected a colour like #1e1e2e")
        return Validation(
            True,
            "schema",
            "polybar has no config validator; checked the keys, colours, fonts, module names "
            "and the options each module reads",
            tuple(warnings),
        )

    # -- applying ---------------------------------------------------------
    def apply(self, edits: list[Edit], *, restart: bool = True) -> ApplyResult:
        if self.guard is None:
            raise RuntimeError("no backup guard configured")
        result: ApplyResult | None = None
        for edit in edits:
            validation = self.validate_edit(edit)
            if not validation.ok:
                return ApplyResult(ok=False, path=edit.path, reason=validation.message)
            was_running = self.running()
            result = apply_change(
                edit.path,
                edit.after,
                guard=self.guard,
                expected=edit.state,
                reload=(lambda: self.restart()) if restart else None,
                verify=(lambda: _require_bar(self.running)) if restart and was_running else None,
                summary=edit.summary,
            )
            if not result.ok:
                return result
            self.load()
        return result or ApplyResult(ok=True, path=self.primary or Path("."))


def _require_bar(running) -> None:
    if not running():
        raise RuntimeError("polybar is not running after the restart, so the bar was put back")


def _include_directives(doc: IniDocument) -> list[tuple[str, str]]:
    """The include directives in a document, as (key, value) in file order."""
    return [
        (entry.key, entry.value)
        for entry in doc.entries()
        if entry.key in ("include-file", "include-directory") and entry.value.strip()
    ]


def _resolve_include(source: Path, key: str, value: str) -> tuple[tuple[Path, ...], bool]:
    """What a directive points at, and whether the target was there.

    A relative path is resolved against the file the directive is written in,
    which is what polybar does; a directory is read once, in name order, and not
    descended into.
    """
    written = value.strip().strip('"')
    target = Path(os.path.expanduser(written))
    if not target.is_absolute():
        target = source.parent / target
    if key == "include-file":
        return ((target,) if target.is_file() else ()), not target.is_file()
    if target.is_dir():
        return tuple(child for child in sorted(target.iterdir()) if child.is_file()), False
    return (), True


def _section_index(nodes: list, section: str) -> int | None:
    for index, node in enumerate(nodes):
        if isinstance(node, SectionLine) and node.name == section:
            return index
    return None


def _set_in_section(nodes: list, section: str, setting, text: str) -> list:
    start = _section_index(nodes, section)
    if start is None:
        raise ValueError(f"section [{section}] is not in this file")
    end = len(nodes)
    for index in range(start + 1, len(nodes)):
        if isinstance(nodes[index], SectionLine):
            end = index
            break
    # The last line for a key is the one polybar reads, so that is the one to
    # change; writing an earlier duplicate would leave the value as it was.
    for index in reversed(range(start + 1, end)):
        node = nodes[index]
        if isinstance(node, KeyLine) and node.key == setting.name:
            nodes[index] = node.with_value(text)
            return nodes
    nodes.insert(end, KeyLine("", setting.name, " = ", text, "", "\n", section))
    if end == len(nodes) - 1 and not isinstance(nodes[-1], RawLine):
        nodes.insert(end + 1, RawLine("", "\n"))
    return nodes


def session_for(discovery: Discovery, guard: Guard | None = None, **kw) -> PolybarSession:
    return PolybarSession(discovery, guard, **kw)


__all__ = ["PolybarSession", "preview", "restart_bar", "session_for"]
