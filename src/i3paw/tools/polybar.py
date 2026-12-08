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
from dataclasses import replace
from pathlib import Path

from .. import parsers
from ..config.apply import ApplyResult, apply_change, preview
from ..config.backup import Guard
from ..config.paths import Discovery
from ..config.state import FileState, capture
from ..parsers.ini import IniDocument, KeyLine, RawLine, SectionLine, parse_ini
from ..schema import modules as module_schema
from ..schema import modules as module_schema
from ..schema import polybar as schema
from ..schema.model import BOOL, COLOR, ENUM, INT, validate as validate_setting
from .i3 import Edit, Validation

COLOUR_OK = ("#",)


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
        self.docs = {}
        self.states = {}
        for path in self.paths:
            try:
                text = path.read_text(encoding="utf-8", errors="surrogateescape")
            except OSError:
                continue
            self.docs[path] = parse_ini(text, "polybar", inline_comments=True)
            self.states[path] = capture(path)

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
    def bars(self) -> list[str]:
        return [name for name in self._doc().sections() if name.startswith("bar/")]

    def modules(self) -> list[str]:
        return [name.split("/", 1)[1] for name in self._doc().sections() if name.startswith("module/")]

    def raw(self, section: str, key: str) -> str | None:
        found = [e for e in self._doc().entries() if e.section == section and e.key == key]
        return found[-1].value if found else None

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
        return [
            entry.key
            for entry in self._doc().entries()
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
        return len(
            [
                entry
                for entry in self._doc().entries()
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
        block = ["\n", f"[module/{name}]\n", f"type = {type_value}\n"]
        nodes.append(RawLine("", "".join(block)))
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
        doc = self._doc()
        section = f"module/{name}"
        nodes = list(doc.nodes)
        start = _section_index(nodes, section)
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
        return Edit(self.primary, self.text(), after, f"no [module/{name}]", self.states.get(self.primary))

    def plan_module_options(self, name: str, changes: dict[str, str]) -> Edit | None:
        """Change options inside one [module/name] section."""
        if name not in self.modules():
            raise ValueError(f"there is no [module/{name}] section")
        found = module_schema.module_for(self.module_type(name) or "")
        if found is None:
            raise ValueError(f"[module/{name}] has no type this app knows")
        doc = self._doc()
        for key, text in changes.items():
            setting = module_schema.option(found, key)
            if setting is None:
                raise KeyError(f"{key} is not an option of {found.type}")
            problem = validate_setting(setting, text)
            if problem:
                raise ValueError(problem)
        nodes = list(doc.nodes)
        section = f"module/{name}"
        for key, text in changes.items():
            nodes = _set_in_section(nodes, section, module_schema.option(found, key), text)
        after = IniDocument(doc.text, tuple(nodes), tool="polybar").render()
        edit = Edit(self.primary, self.text(), after,
                    f"{len(changes)} option{'s' if len(changes) != 1 else ''} of [module/{name}]",
                    self.states.get(self.primary))
        return edit if edit.changed else None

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
        return [
            entry.key
            for entry in self._doc().entries()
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
        return len(
            [
                entry
                for entry in self._doc().entries()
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
        doc = self._doc()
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
        return Edit(self.primary, self.text(), after, f"no [module/{name}]", self.states.get(self.primary))

    def plan_module_options(self, name: str, changes: dict[str, str]) -> Edit | None:
        """Change options inside one [module/name] section."""
        if name not in self.modules():
            raise ValueError(f"there is no [module/{name}] section")
        found = module_schema.module_for(self.module_type(name) or "")
        if found is None:
            raise ValueError(f"[module/{name}] has no type this app knows")
        doc = self._doc()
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
        edit = Edit(self.primary, self.text(), after,
                    f"{len(changes)} option{'s' if len(changes) != 1 else ''} of [module/{name}]",
                    self.states.get(self.primary))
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
    for index in range(start + 1, end):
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
