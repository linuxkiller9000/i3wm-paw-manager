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
from dataclasses import dataclass, field
from pathlib import Path

from ..config.apply import ApplyResult, apply_change, preview
from ..config.backup import Guard
from ..config.paths import Discovery
from ..config.state import FileState, capture
from ..parsers.ini import IniDocument, KeyLine, RawLine, SectionLine, parse_ini
from ..schema import dunst as schema
from ..schema.model import validate as validate_setting
from .i3 import Edit, Validation


#: How a rule's filters read in a sentence, so the page can say what a rule
#: matches instead of handing the keys back.
MATCH_WORDS = {
    "appname": "the application is",
    "summary": "the summary contains",
    "body": "the body contains",
    "category": "the category is",
    "urgency": "the urgency is",
    "msg_urgency": "the urgency is",
    "stack_tag": "the stack tag is",
    "icon": "the icon is",
    "match_transient": "it is transient:",
    "match_dbusclient": "the dbus client is",
}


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

    def is_rule(self, section: str) -> bool:
        """A section dunst treats as a rule: any name that is not one of its own."""
        return (
            section not in ("global", "experimental")
            and section not in schema.URGENCY_SECTIONS
        )

    def rules(self) -> list[str]:
        """The rule sections the files have, in the order dunst applies them."""
        return [name for name in self.sections() if self.is_rule(name)]

    def _setting(self, section: str, key: str):
        """The setting for a key, in a rule section or one of dunst's own."""
        if self.is_rule(section):
            return schema.rule_field(key)
        return schema.option(section, key)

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
                if self._setting(section, entry.key) is not None:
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
            setting = self._setting(section, key)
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

    def plan_add_rule(self, name: str) -> Edit:
        """A new, empty rule section at the end of the file being edited."""
        cleaned = name.strip()
        if not cleaned or cleaned.startswith("["):
            raise ValueError("a rule needs a name")
        if cleaned in self.sections():
            raise ValueError(f"there is already a [{cleaned}] section")
        doc = self._doc()
        nodes = list(doc.nodes)
        if nodes and not (isinstance(nodes[-1], RawLine) and nodes[-1].text.endswith("\n")):
            nodes.append(RawLine("", "\n"))
        nodes.append(RawLine("", f"\n[{cleaned}]\n"))
        after = IniDocument(doc.text, tuple(nodes), tool="dunst").render()
        return Edit(
            self.primary,
            self.text(),
            after,
            f"a new rule [{cleaned}]",
            self.states.get(self.primary),
        )

    def plan_remove_rule(self, name: str) -> Edit:
        """Drop a whole rule section, from the file that defines it."""
        if name not in self.rules():
            raise ValueError(f"there is no [{name}] rule section")
        path = self.owner_section(name) or self.primary
        doc = self._doc(path)
        nodes = list(doc.nodes)
        start = _section_index(nodes, name)
        end = len(nodes)
        for index in range(start + 1, len(nodes)):
            if isinstance(nodes[index], SectionLine):
                end = index
                break
        while end > start and isinstance(nodes[end - 1], RawLine) and not nodes[end - 1].text.strip():
            end -= 1
        kept = nodes[:start] + nodes[end:]
        after = IniDocument(doc.text, tuple(kept), tool="dunst").render()
        return Edit(path, self.text(path), after, f"no rule [{name}]", self.states.get(path))

    def plan_move_rule(self, name: str, delta: int) -> Edit:
        """Move a rule section earlier or later among the rules in its file.

        dunst applies rules in file order and a later rule overrides an earlier
        one that set the same key, so where a rule sits is part of what it
        means. Only the sections move: every line inside them, and every line
        outside them, keeps its text.
        """
        if name not in self.rules():
            raise ValueError(f"there is no [{name}] rule section")
        if delta == 0:
            raise ValueError("a move needs a direction")
        path = self.owner_section(name) or self.primary
        doc = self._doc(path)
        nodes = list(doc.nodes)
        spans: list[list] = []
        for index, node in enumerate(nodes):
            if isinstance(node, SectionLine) and self.is_rule(node.name):
                spans.append([node.name, index, len(nodes)])
        for position in range(len(spans) - 1):
            spans[position][2] = spans[position + 1][1]
        names = [span[0] for span in spans]
        if name not in names:
            raise ValueError(f"[{name}] is not defined in {path.name}")
        here = names.index(name)
        there = here + delta
        if not 0 <= there < len(spans):
            edge = "last" if delta > 0 else "first"
            raise ValueError(f"[{name}] is already the {edge} rule in {path.name}")
        start_a, end_a = spans[here][1], spans[here][2]
        start_b, end_b = spans[there][1], spans[there][2]
        block_a = nodes[start_a:end_a]
        block_b = nodes[start_b:end_b]
        if delta > 0:
            moved = nodes[:start_a] + block_b + block_a + nodes[end_b:]
        else:
            moved = nodes[:start_b] + block_a + block_b + nodes[end_b:]
        after = IniDocument(doc.text, tuple(moved), tool="dunst").render()
        direction = "up" if delta < 0 else "down"
        return Edit(path, self.text(path), after, f"[{name}] moved {direction}", self.states.get(path))

    def describe_rule(self, name: str) -> str:
        """What a rule matches, in the words a person reads rather than in keys."""
        filters: list[tuple[str, str]] = []
        for key in [
            entry.key
            for path in self.files()
            for entry in self.docs[path].entries()
            if entry.section == name and schema.is_match(entry.key)
        ]:
            raw = self.raw(name, key)
            if raw is not None:
                filters.append((key, unquote(raw)))
        if not filters:
            return "matches every notification, because it has no filter"
        parts = [f"{MATCH_WORDS.get(key, key)} {value}" for key, value in filters]
        return "matches when " + " and ".join(parts)

    def owner_section(self, section: str) -> Path | None:
        """The file a section is written in: the first one that has it."""
        for path in self.files():
            if section in self.docs[path].sections():
                return path
        return None

    def rule_warnings(self, name: str) -> list[str]:
        """What is worth saying about a rule before it is applied."""
        out: list[str] = []
        keys = [
            entry.key
            for path in self.files()
            for entry in self.docs[path].entries()
            if entry.section == name
        ]
        if not keys:
            out.append(f"[{name}] has no settings yet")
            return out
        if not any(schema.is_match(key) for key in keys):
            out.append(
                f"[{name}] has no filter, so it matches every notification; "
                "dunst applies it to all of them"
            )
        return out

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
                setting = self._setting(section, entry.key)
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
    # dunst keeps the last value it reads, so the last line for a key is the one
    # to change, and an earlier duplicate stays as it was.
    for index in reversed(range(start + 1, end)):
        node = nodes[index]
        if isinstance(node, KeyLine) and node.key == key:
            nodes[index] = node.with_value(_quote_like(node.value, value))
            return nodes
    nodes.insert(end, KeyLine("", key, " = ", value, "", "\n", section))
    return nodes


def session_for(discovery: Discovery, guard: Guard | None = None, **kw) -> DunstSession:
    return DunstSession(discovery, guard, **kw)


@dataclass(frozen=True)
class Probe:
    """One question asked of a program, and what came back."""

    argv: tuple[str, ...]
    returncode: int
    stdout: str = ""
    stderr: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    def said(self) -> str:
        """The first line the program printed, or nothing if it printed none."""
        text = (self.stderr or self.stdout).strip()
        return text.splitlines()[0].strip() if text else ""


def _probe(argv: list[str], env: dict[str, str] | None = None) -> Probe:
    """Run a command that is only being asked something, never told to write."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=10, env=env)
    except (OSError, subprocess.SubprocessError) as error:
        return Probe(tuple(argv), 127, "", str(error))
    return Probe(tuple(argv), done.returncode, done.stdout or "", done.stderr or "")


@dataclass(frozen=True)
class Live:
    """What a running dunst says about itself right now.

    Every field is None when the question could not be asked: no dunst process,
    no dunstctl, or a dunstctl older than the subcommand. None is not "no", and
    the note says which of those it was.
    """

    running: bool
    paused: bool | None = None
    commands: tuple[str, ...] = ()
    counts: dict[str, int] = field(default_factory=dict)
    note: str = ""

    def can(self, command: str) -> bool:
        return self.running and command in self.commands

    def state_line(self) -> str:
        """The sentence the page shows, in the words a person reads."""
        if not self.running:
            return "dunst is not running: " + (self.note or "no process")
        if self.note:
            return "dunst is running, but " + self.note
        said = "dunst is running"
        if self.paused is True:
            said += ", paused"
        elif self.paused is False:
            said += ", not paused"
        for kind in ("displayed", "waiting", "history"):
            if kind in self.counts:
                said += f", {self.counts[kind]} {kind}"
        return said


class DunstControl:
    """The live side of dunst: pause it, close what is up, bring one back, test.

    The app edits files; this asks the running daemon what it is doing and
    changes its state for the session. Nothing here writes a config, and every
    action reports what actually happened rather than what was asked: a dunstctl
    that is missing, too old for a subcommand, or refused, says so.

    What a dunstctl can do is read from its own ``--help`` rather than assumed,
    because the subcommands differ between dunst versions: 1.5 has no ``count``
    and no ``history``, so on that daemon the page offers no counts rather than
    zeros that mean nothing.
    """

    TEST_SUMMARY = "i3paw"
    TEST_BODY = "A test notification from i3paw, drawn with the config in this window."

    def __init__(self, *, which=None, run=None, env=None, running=None) -> None:
        self.which = which or shutil.which
        self.run = run or _probe
        self.env = dict(os.environ if env is None else env)
        self.running = running or (lambda: bool(_pids()))
        self._commands: tuple[str, ...] | None = None

    # -- what can be asked ------------------------------------------------
    def binary(self) -> str | None:
        return self.which("dunstctl")

    def commands(self) -> tuple[str, ...]:
        """The subcommands this dunstctl has, read from its own help."""
        if self._commands is not None:
            return self._commands
        exe = self.binary()
        if exe is None:
            self._commands = ()
            return self._commands
        probe = self.run([exe, "--help"], self.env)
        names: list[str] = []
        if probe.ok:
            for line in probe.stdout.splitlines():
                words = line.split()
                if not words:
                    continue
                # a subcommand is one word, and several of them carry a hyphen:
                # set-paused, close-all, history-pop.
                word = words[0]
                if word.islower() and word.replace("-", "").isalpha():
                    names.append(word)
        self._commands = tuple(dict.fromkeys(names))
        return self._commands

    def paused(self) -> bool | None:
        if "is-paused" not in self.commands():
            return None
        probe = self.run([self.binary(), "is-paused"], self.env)
        if not probe.ok:
            return None
        answer = probe.stdout.strip().lower()
        if answer == "true":
            return True
        if answer == "false":
            return False
        return None

    def counts(self) -> dict[str, int]:
        """How many notifications dunst is showing, holding and remembering."""
        if "count" not in self.commands():
            return {}
        out: dict[str, int] = {}
        for kind in ("displayed", "waiting", "history"):
            probe = self.run([self.binary(), "count", kind], self.env)
            text = probe.stdout.strip()
            if probe.ok and text.isdigit():
                out[kind] = int(text)
        return out

    def live(self) -> Live:
        if not self.running():
            return Live(False, note="no dunst process is running, so nothing will pick a change up")
        if self.binary() is None:
            return Live(True, note="dunstctl is not installed, so its state cannot be asked or changed")
        commands = self.commands()
        if not commands:
            return Live(True, note="dunstctl did not answer --help, so its state cannot be asked")
        return Live(True, self.paused(), commands, self.counts())

    # -- what can be done -------------------------------------------------
    def send_test(self, summary: str | None = None, body: str | None = None, urgency: str = "normal") -> str:
        """Send one notification through whatever is installed to send one."""
        words = ["-u", urgency, summary or self.TEST_SUMMARY, body or self.TEST_BODY]
        for name in ("dunstify", "notify-send"):
            exe = self.which(name)
            if exe is None:
                continue
            probe = self.run([exe, *words], self.env)
            if probe.ok:
                return f"sent with {name}"
            return f"{name} refused: {probe.said() or 'no message'}"
        return "neither dunstify nor notify-send is installed, so nothing can be sent"

    def set_paused(self, paused: bool) -> str:
        return self._do("set-paused", "true" if paused else "false")

    def close_all(self) -> str:
        return self._do("close-all")

    def pop_history(self) -> str:
        return self._do("history-pop")

    def _do(self, command: str, *args: str) -> str:
        live = self.live()
        if not live.running:
            return live.note
        if live.note:
            # no dunstctl, or one that will not answer: the note says which, and
            # it is a better answer than "this dunstctl has no such command".
            return live.note
        if command not in live.commands:
            return f"this dunstctl has no {command} command"
        probe = self.run([self.binary(), command, *args], self.env)
        if probe.ok:
            return f"{command} done"
        return f"{command} refused: {probe.said() or 'no message'}"


__all__ = ["DunstControl", "DunstSession", "Live", "Probe", "reload_dunst", "session_for"]
