"""TOML, read and written line by line.

Alacritty's config file is TOML. Running a file through a TOML serializer would
lose the comments, the key order and the spacing that make a config readable,
so this parser keeps every line as it found it and changes only the value it was
asked to change, the way the other dialects in this package do.

What it understands is what alacritty's own config uses: tables
(``[colors.primary]``), arrays of tables (``[[colors.indexed_colors]]``, kept and
never edited), keys with scalar values, inline tables
(``padding = { x = 12, y = 12 }``, edited one member at a time) and comments.
A value that runs over more than one line is kept verbatim and left alone:
guessing where a multi-line value ends is how a writer corrupts a file.

Read from alacritty 0.17's man page (alacritty(5)) for the shape of the file and
from ``alacritty/src/config/mod.rs`` for how the file is actually read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .base import Document, Entry, find_comment, split_lines

TABLE_RE = re.compile(
    r"^(?P<prefix>[ \t]*)(?P<open>\[\[|\[)(?P<name>[^\]]+)(?P<close>\]\]|\])(?P<suffix>.*)$"
)
KEY_RE = re.compile(
    r"^(?P<prefix>[ \t]*)(?P<key>[A-Za-z0-9_.\"\-]+)(?P<sep>[ \t]*=[ \t]*)(?P<value>.*)$"
)
MEMBER_RE = re.compile(
    r"^(?P<lead>[ \t]*)(?P<key>[A-Za-z0-9_.\"\-]+)(?P<sep>[ \t]*=[ \t]*)(?P<value>.*?)(?P<trail>[ \t]*)$"
)


@dataclass(frozen=True)
class RawLine:
    text: str
    eol: str

    def render(self) -> str:
        return self.text + self.eol


@dataclass(frozen=True)
class TableLine:
    prefix: str
    name: str
    array: bool
    suffix: str
    eol: str

    def render(self) -> str:
        if self.array:
            return f"{self.prefix}[[{self.name}]]{self.suffix}{self.eol}"
        return f"{self.prefix}[{self.name}]{self.suffix}{self.eol}"

    @property
    def path(self) -> tuple[str, ...]:
        return split_dotted(self.name)


@dataclass(frozen=True)
class KeyLine:
    prefix: str
    key: str
    sep: str
    value: str
    suffix: str
    eol: str
    table: tuple[str, ...]

    def render(self) -> str:
        return f"{self.prefix}{self.key}{self.sep}{self.value}{self.suffix}{self.eol}"

    def with_value(self, value: str) -> "KeyLine":
        return replace(self, value=value)


def split_dotted(name: str) -> tuple[str, ...]:
    """Split a dotted table or key name, leaving quoted parts whole."""
    parts: list[str] = []
    current = ""
    quote = ""
    for ch in name:
        if quote:
            if ch == quote:
                quote = ""
            current += ch
        elif ch in "\"'":
            quote = ch
            current += ch
        elif ch == ".":
            parts.append(current.strip().strip("\"'"))
            current = ""
        else:
            current += ch
    parts.append(current.strip().strip("\"'"))
    return tuple(part for part in parts if part)


def _closes(text: str) -> bool:
    """True when every quote and bracket the text opens is closed again."""
    i = 0
    n = len(text)
    depth = 0
    quote = ""
    while i < n:
        if quote:
            if text.startswith(quote, i):
                i += len(quote)
                quote = ""
                continue
            if len(quote) == 1 and quote == '"' and text[i] == "\\":
                i += 2
                continue
            i += 1
            continue
        if text.startswith('"""', i) or text.startswith("'''", i):
            quote = text[i : i + 3]
            i += 3
            continue
        ch = text[i]
        if ch in "\"'":
            quote = ch
            i += 1
            continue
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        i += 1
    return quote == "" and depth <= 0


def _split_comment(value: str) -> tuple[str, str]:
    """The value, then whatever trailing space and comment followed it."""
    index = find_comment(value, chars="#", quotes="\"'")
    if index < 0:
        head = value.rstrip(" \t")
        return head, value[len(head) :]
    head = value[:index].rstrip(" \t")
    return head, value[len(head) :]


def decode(raw: str) -> str:
    """A TOML value as the text it holds (strings lose their quotes)."""
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        inner = value[1:-1]
        if value[0] == '"':
            return (
                inner.replace('\\"', '"')
                .replace("\\\\", "\\")
                .replace("\\n", "\n")
                .replace("\\t", "\t")
            )
        return inner
    return value


def quote(value: str) -> str:
    """A string as TOML writes it."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def inline_members(raw: str) -> list[tuple[str, str, str, str, str]]:
    """(lead, key, sep, value, trail) for each member of an inline table."""
    value = raw.strip()
    if not (value.startswith("{") and value.endswith("}")):
        return []
    out: list[tuple[str, str, str, str, str]] = []
    for piece in re.split(r"(,)", value[1:-1]):
        if piece == ",":
            continue
        match = MEMBER_RE.match(piece)
        if match:
            out.append(
                (
                    match.group("lead"),
                    match.group("key"),
                    match.group("sep"),
                    match.group("value"),
                    match.group("trail"),
                )
            )
    return out


def _inline_set(raw: str, member: str, encoded: str) -> str:
    """One member of an inline table replaced, or added when it is not there."""
    value = raw.strip()
    if not (value.startswith("{") and value.endswith("}")):
        return f"{{ {member} = {encoded} }}"
    pieces = re.split(r"(,)", value[1:-1])
    found = False
    for index, piece in enumerate(pieces):
        if piece == ",":
            continue
        match = MEMBER_RE.match(piece)
        if match and match.group("key").strip().strip("\"'") == member:
            pieces[index] = (
                f"{match.group('lead')}{match.group('key')}{match.group('sep')}"
                f"{encoded}{match.group('trail')}"
            )
            found = True
            break
    if found:
        return "{" + "".join(pieces) + "}"
    existing = [
        f"{m.group('key').strip()}{m.group('sep')}{m.group('value').strip()}"
        for m in (MEMBER_RE.match(p) for p in pieces if p.strip() and p != ",")
        if m
    ]
    existing.append(f"{member} = {encoded}")
    return "{ " + ", ".join(existing) + " }"


def _with_eol(node, eol: str):
    if getattr(node, "eol", "") == eol:
        return node
    return replace(node, eol=eol)


class TomlDocument(Document):
    tool = "alacritty"

    def entries(self) -> list[Entry]:
        out: list[Entry] = []
        for index, node in enumerate(self.nodes):
            if not isinstance(node, KeyLine):
                continue
            out.append(
                Entry(
                    tool=self.tool,
                    key=".".join(node.table + (node.key,)),
                    value=decode(node.value),
                    node=node,
                    section=".".join(node.table) or None,
                    block=node.table,
                    line=index,
                )
            )
        return out

    # -- reading ----------------------------------------------------------
    def tables(self) -> list[tuple[str, ...]]:
        return [node.path for node in self.nodes if isinstance(node, TableLine)]

    def find(self, table: tuple[str, ...], key: str) -> KeyLine | None:
        found: KeyLine | None = None
        for node in self.nodes:
            if isinstance(node, KeyLine) and node.table == table and node.key == key:
                found = node
        return found

    def get(self, table: tuple[str, ...], key: str) -> str | None:
        node = self.find(table, key)
        return None if node is None else decode(node.value)

    def get_member(self, table: tuple[str, ...], key: str, member: str) -> str | None:
        node = self.find(table, key)
        if node is None:
            return None
        for _lead, name, _sep, value, _trail in inline_members(node.value):
            if name.strip().strip("\"'") == member:
                return decode(value)
        return None

    # -- writing ----------------------------------------------------------
    def set(self, table: tuple[str, ...], key: str, encoded: str) -> "TomlDocument":
        """One key set to ``encoded``, adding the key or the table when missing."""
        node = self.find(table, key)
        if node is not None:
            nodes = [
                item.with_value(encoded) if item is node else item for item in self.nodes
            ]
            return type(self)(self.text, nodes)
        return type(self)(self.text, _insert(list(self.nodes), table, key, encoded))

    def set_member(
        self, table: tuple[str, ...], key: str, member: str, encoded: str
    ) -> "TomlDocument":
        """One member of an inline table set, leaving the rest of it untouched."""
        node = self.find(table, key)
        if node is None:
            return self.set(table, key, f"{{ {member} = {encoded} }}")
        new_value = _inline_set(node.value, member, encoded)
        nodes = [item.with_value(new_value) if item is node else item for item in self.nodes]
        return type(self)(self.text, nodes)


def _insert(nodes: list, table: tuple[str, ...], key: str, encoded: str) -> list:
    """A new key line: inside its table when the table exists, else a new table."""
    start: int | None = None
    for index, node in enumerate(nodes):
        if isinstance(node, TableLine) and node.path == table and not node.array:
            start = index
    if start is None:
        if nodes and getattr(nodes[-1], "eol", "\n") == "":
            nodes[-1] = _with_eol(nodes[-1], "\n")
        if nodes and nodes[-1].render().strip() != "":
            nodes.append(RawLine("", "\n"))
        nodes.append(TableLine("", ".".join(table), False, "", "\n"))
        nodes.append(KeyLine("", key, " = ", encoded, "", "\n", table))
        return nodes

    end = len(nodes)
    for index in range(start + 1, len(nodes)):
        if isinstance(nodes[index], TableLine):
            end = index
            break
    insert_at = end
    while insert_at - 1 > start:
        previous = nodes[insert_at - 1]
        if isinstance(previous, RawLine) and previous.text.strip() == "":
            insert_at -= 1
            continue
        break
    if insert_at > 0 and getattr(nodes[insert_at - 1], "eol", "\n") == "":
        nodes[insert_at - 1] = _with_eol(nodes[insert_at - 1], "\n")
    nodes.insert(insert_at, KeyLine("", key, " = ", encoded, "", "\n", table))
    return nodes


def parse_toml(text: str, tool: str = "alacritty") -> TomlDocument:
    nodes: list[object] = []
    table: tuple[str, ...] = ()
    pending = ""
    for content, eol in split_lines(text):
        if pending:
            pending += content + eol
            nodes.append(RawLine(content, eol))
            if _closes(pending):
                pending = ""
            continue
        stripped = content.strip()
        if not stripped or stripped.startswith("#"):
            nodes.append(RawLine(content, eol))
            continue

        header = TABLE_RE.match(content)
        if header and len(header.group("open")) == len(header.group("close")):
            name = header.group("name").strip()
            array = header.group("open") == "[["
            table = () if array else split_dotted(name)
            nodes.append(
                TableLine(header.group("prefix"), name, array, header.group("suffix"), eol)
            )
            continue

        entry = KEY_RE.match(content)
        if entry:
            value, suffix = _split_comment(entry.group("value"))
            if not _closes(value):
                # A value that continues on the next line: kept, never edited.
                pending = value
                nodes.append(RawLine(content, eol))
                continue
            nodes.append(
                KeyLine(
                    entry.group("prefix"),
                    entry.group("key"),
                    entry.group("sep"),
                    value,
                    suffix,
                    eol,
                    table,
                )
            )
            continue

        nodes.append(RawLine(content, eol))
    return TomlDocument(text, nodes)


def parse(text: str) -> TomlDocument:
    return parse_toml(text)


__all__ = [
    "KeyLine",
    "RawLine",
    "TableLine",
    "TomlDocument",
    "decode",
    "inline_members",
    "parse",
    "parse_toml",
    "quote",
    "split_dotted",
]
