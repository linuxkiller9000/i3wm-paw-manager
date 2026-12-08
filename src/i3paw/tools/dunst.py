"""A dunstrc as a session: read the file and its drop-ins, stage, check, reload.

dunst reads a base ``dunstrc`` and then every file in ``dunstrc.d`` in
alphabetical order, so a key can be set in more than one of them and the last
one wins. That is the whole shape of this module: a change is written to the
file that currently decides the value, not to the base file, or the change would
be silently shadowed by a drop-in that sets the same key later.

dunst has no config validator either. The check here is three things: the files
still parse, every key in the result is a key dunst reads in that section (with
the removed ones named as removed), and after the write dunst is asked to reload
and is looked for. A reload that leaves no dunst running is a failure and the
previous bytes go back, because a session without a notification daemon is worse
than an old one.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from ..config.apply import ApplyResult, apply_change, preview
from ..config.backup import Guard
from ..config.paths import Discovery
from ..config.state import FileState, capture
from ..parsers.ini import IniDocument, KeyLine, RawLine, SectionLine, parse_ini
from ..schema import dunst as schema
from ..schema.model import validate as validate_setting
from .i3 import Edit, Validation


def _unquote(text: str) -> str:
    """The value dunst ends up with: a quoted value loses its quotes."""
    value = text.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


# the page shows values as dunst reads them, without the quotes a file may use
unquote = _unquote


def _quote_like(old: str, value: str) -> str:
    """Write a value the way the line that held it was written.

    The fixture, and most dunstrcs, quote colours and commands. dunst reads both
    forms, so the app keeps whichever one the line already had instead of
    rewriting a whole file's style one edit at a time.
    """
    previous = old.strip()
    if len(previous) >= 2 and previous[0] == previous[-1] and previous[0] in "\"'":
        return f"{previous[0]}{value}{previous[0]}"
    return value


def _pids() -> list[int]:
    out: list[int] = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            name = (entry / "comm").read_text().strip()
        except OSError:
            continue
        if name in ("dunst", "dunstdbus"):
            out.append(int(entry.name))
    return out


def reload_dunst(binary: str = "dunstctl") -> None:
    """Ask a running dunst to re-read its files.

    dunstctl reload is the documented way to pick up edited files; a missing
    dunstctl is not an error here, because the caller has already checked that
    dunst is running before asking for a reload.
    """
    exe = shutil.which(binary)
    if exe is None:
        return
    subprocess.run([exe, "reload"], check=False, capture_output=True, timeout=10)


class DunstSession:
    tool = "dunst"

    def __init__(
        self,
        discovery: Discovery,
        guard: Guard | None = None,
        reload=None,
        running=None,
    ) -> None:
        self.discovery = discovery
        self.guard = guard
        self.reload = reload or reload_dunst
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
            # dunst's parser takes # and ; at the start of a line as comments,
            # and # inside a value as a colour. Nothing here is an inline comment.
            self.docs[path] = parse_ini(text, "dunst", inline_comments=False)
            self.states[path] = capture(path)

    @property
    def primary(self) -> Path | None:
        return self.discovery.primary

    def _doc(self, path: Path | None = None) -> IniDocument:
        target = path or self.primary
        if target is None or target not in self.docs:
            raise KeyError("no dunst config is loaded")
        return self.docs[target]

    def text(self, path: Path | None = None) -> str:
        return self._doc(path).render()

    def files(self) -> list[Path]:
        """The base file first, then the drop-ins in the order dunst reads them."""
        primary = self.primary
        return ([primary] if primary in self.docs else []) + [
            path for path in self.docs if path != primary
        ]

    # -- reading ----------------------------------------------------------
    def sections(self) -> list[str]:
        out: list[str] = []
        for path in self.files():
            for name in self.docs[path].sections():
                if name not in out:
                    out.append(name)
        return out

    def urgency_sections(self) -> list[str]:
        """The urgency sections the file actually has, in the order dunst reads them."""
        return [name for name in self.sections() if name in schema.URGENCY_SECTIONS]

    def owner(self, section: str, key: str) -> Path | None:
        """The file whose value for this key wins: the last one that sets it."""
        found = None
        for path in self.files():
            for entry in self.docs[path].entries():
                if entry.section == section and entry.key == key:
                    found = path
        return found

    def raw(self, section: str, key: str) -> str | None:
        """The value dunst ends up with, as the file spells it."""
        path = self.owner(section, key)
        if path is None:
            return None
        value = None
        for entry in self.docs[path].entries():
            if entry.section == section and entry.key == key:
                value = entry.value
        return value

    def value(self, setting, section: str = "global") -> str | None:
        return self.raw(section, setting.name)

    def values(self, section: str = "global") -> dict[str, str | None]:
        found = schema.section(section)
        if found is None:
            return {}
        return {setting.name: self.raw(section, setting.name) for setting in found.settings}

    def unknown_keys(self, section: str) -> list[tuple[str, str]]:
        """Keys in a section that dunst does not read there, with why.

        A key dunst used to read comes back with what replaced it; anything else
        is a key no version of dunst reads in this section.
        """
        out: list[tuple[str, str]] = []
        for path in self.files():
            for entry in self.docs[path].entries():
                if entry.section != section:
                    continue
                if schema.option(section, entry.key) is not None:
                    continue
                if any(key == entry.key for key, _why in out):
                    continue
                reason = schema.removed(entry.key)
                if not reason:
                    elsewhere = _section_that_reads(entry.key, section)
                    if elsewhere:
                        reason = f"dunst reads it in [{elsewhere}], not here"
                out.append((entry.key, reason or ""))
        return out

    # -- planning ---------------------------------------------------------
    def plan_changes(self, changes: list[tuple[str, str, str]]) -> list[Edit]:
        """One edit per file, for (section, key, value) triples.

        Each change goes to the file that decides the value today, so a drop-in
        that sets the key later does not quietly win over the edit.
        """
        by_file: dict[Path, list[tuple[str, str, str]]] = {}
        for section, key, value in changes:
            setting = schema.option(section, key)
            if setting is None:
                raise KeyError(f"{key} is not a key dunst reads in [{section}]")
            problem = validate_setting(setting, _unquote(value))
            if problem:
                raise ValueError(problem)
            path = self.owner(section, key) or self.primary
            by_file.setdefault(path, []).append((section, key, value))

        edits: list[Edit] = []
        for path, entries in by_file.items():
            nodes = list(self._doc(path).nodes)
            for section, key, value in entries:
                nodes = _set_in_section(nodes, section, key, value)
            after = IniDocument(self._doc(path).text, tuple(nodes), tool="dunst").render()
            summary = f"{len(entries)} setting{'s' if len(entries) != 1 else ''} in {path.name}"
            edit = Edit(path, self.text(path), after, summary, self.states.get(path))
            if edit.changed:
                edits.append(edit)
        return edits

    # -- checking ---------------------------------------------------------
    def validate_edit(self, edit: Edit) -> Validation:
        warnings: list[str] = []
        doc = parse_ini(edit.after, "dunst", inline_comments=False)
        for entry in doc.entries():
            if not entry.section:
                return Validation(
                    False,
                    "schema",
                    f"{entry.key} is outside any [section], which dunst refuses to read",
                )
        for section in doc.sections():
            known = schema.section(section)
            for entry in doc.entries():
                if entry.section != section:
                    continue
                setting = schema.option(section, entry.key)
                if setting is None:
                    reason = schema.removed(entry.key)
                    if reason:
                        warnings.append(f"[{section}] {entry.key} was removed: {reason}")
                    elif known is not None or section in schema.URGENCY_SECTIONS:
                        warnings.append(
                            f"[{section}] {entry.key} is not a key dunst reads in this section"
                        )
                    continue
                problem = validate_setting(setting, _unquote(entry.value))
                if problem:
                    return Validation(False, "schema", problem)
        return Validation(
            True,
            "schema",
            "dunst has no config validator; checked that every key sits in a section, the "
            "keys each section takes, and the value shapes",
            tuple(warnings),
        )

    # -- applying ---------------------------------------------------------
    def apply(self, edits: list[Edit], *, reload: bool = True) -> ApplyResult:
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
                reload=(lambda: self.reload()) if reload and was_running else None,
                verify=(lambda: _require_dunst(self.running)) if reload and was_running else None,
                summary=edit.summary,
            )
            if not result.ok:
                return result
            self.load()
        return result or ApplyResult(ok=True, path=self.primary or Path("."))

    def preview(self, edits: list[Edit]) -> str:
        return "\n\n".join(preview(edit) for edit in edits)


def _require_dunst(running) -> None:
    if not running():
        raise RuntimeError(
            "dunst is not running after the reload, so the files were put back; a config "
            "dunst cannot read makes it exit"
        )


def _section_that_reads(key: str, not_section: str) -> str | None:
    """Another section that does read this key, for the "wrong section" message."""
    for candidate in ("global", "experimental"):
        if candidate != not_section and schema.option(candidate, key) is not None:
            return candidate
    if not_section not in schema.URGENCY_SECTIONS and schema.option("urgency_low", key) is not None:
        return "urgency_*"
    for rule in ("*",):
        if any(setting.name == key for setting in schema.RULES):
            return "a rule section"
    return None


def _section_index(nodes: list, section: str) -> int | None:
    for index, node in enumerate(nodes):
        if isinstance(node, SectionLine) and node.name == section:
            return index
    return None


def _set_in_section(nodes: list, section: str, key: str, value: str) -> list:
    start = _section_index(nodes, section)
    if start is None:
        nodes.append(RawLine("", f"\n[{section}]\n{key} = {value}\n"))
        return nodes
    end = len(nodes)
    for index in range(start + 1, len(nodes)):
        if isinstance(nodes[index], SectionLine):
            end = index
            break
    for index in range(start + 1, end):
        node = nodes[index]
        if isinstance(node, KeyLine) and node.key == key:
            nodes[index] = node.with_value(_quote_like(node.value, value))
            return nodes
    nodes.insert(end, KeyLine("", key, " = ", value, "", "\n", section))
    return nodes


def session_for(discovery: Discovery, guard: Guard | None = None, **kw) -> DunstSession:
    return DunstSession(discovery, guard, **kw)


__all__ = ["DunstSession", "reload_dunst", "session_for"]
