"""INI dialect shared by polybar and dunst.

The two tools read INI with different comment rules, and getting that wrong
mangles colours, so the difference is explicit:

* dunst uses GLib's key-file parser, which has no inline comments. A ``#`` in a
  value is part of the value. Only a line whose first non-space character is
  ``#`` is a comment.
* polybar uses an iniparser build with inline comments on, where ``;`` and
  ``#`` start a comment only when preceded by whitespace. A leading ``#`` at
  the start of a value is a colour (``background = #1e1e2e``), and ``%{F#f00}``
  inside a format string is not a comment either.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .base import Document, Entry, find_comment, split_lines

SECTION_RE = re.compile(r"^(?P<prefix>[ \t]*)\[(?P<name>[^\]]+)\](?P<rest>.*)$")
KEY_RE = re.compile(
    r"^(?P<prefix>[ \t]*)(?P<key>[A-Za-z0-9_.\-\[\]/]+)(?P<sep>[ \t]*[=:][ \t]*)(?P<value>.*)$"
)


@dataclass(frozen=True)
class RawLine:
    text: str
    eol: str

    def render(self) -> str:
        return self.text + self.eol


@dataclass(frozen=True)
class SectionLine:
    prefix: str
    name: str
    suffix: str
    eol: str

    def render(self) -> str:
        return f"{self.prefix}[{self.name}]{self.suffix}{self.eol}"


@dataclass(frozen=True)
class KeyLine:
    prefix: str
    key: str
    sep: str
    value: str
    suffix: str
    eol: str
    section: str | None

    def render(self) -> str:
        return f"{self.prefix}{self.key}{self.sep}{self.value}{self.suffix}{self.eol}"

    def with_value(self, value: str) -> "KeyLine":
        return replace(self, value=value)


def _split_inline_comment(value: str) -> tuple[str, str]:
    """Split a polybar value from its inline comment.

    A comment starts at ``;`` or ``#`` that follows at least one non-space
    character and is preceded by whitespace. That keeps ``#1e1e2e`` and
    ``%{F#f00}`` intact while still handling ``key = value ; note``.
    """
    if not value:
        return value, ""
    for i, ch in enumerate(value):
        if ch not in ";#":
            continue
        if i == 0 or value[i - 1] not in " \t":
            continue
        head = value[:i].rstrip(" \t")
        if not head:
            continue
        return head, value[len(head):]
    return value, ""


def parse_ini(
    text: str,
    tool: str,
    *,
    inline_comments: bool,
) -> "IniDocument":
    nodes: list[object] = []
    section: str | None = None
    for content, eol in split_lines(text):
        stripped = content.strip()
        if not stripped:
            nodes.append(RawLine(content, eol))
            continue
        if stripped.startswith("#") or stripped.startswith(";"):
            nodes.append(RawLine(content, eol))
            continue

        m = SECTION_RE.match(content)
        if m:
            # Whatever follows the closing bracket (spacing, an inline note) is
            # kept verbatim as the suffix, so the line renders unchanged.
            section = m.group("name").strip()
            nodes.append(
                SectionLine(m.group("prefix"), m.group("name"), m.group("rest"), eol)
            )
            continue

        m = KEY_RE.match(content)
        if m:
            value = m.group("value")
            suffix = ""
            if inline_comments:
                value, suffix = _split_inline_comment(value)
            else:
                value = value.rstrip(" \t")
                suffix = m.group("value")[len(value):]
            nodes.append(
                KeyLine(
                    prefix=m.group("prefix"),
                    key=m.group("key"),
                    sep=m.group("sep"),
                    value=value,
                    suffix=suffix,
                    eol=eol,
                    section=section,
                )
            )
            continue

        nodes.append(RawLine(content, eol))

    return IniDocument(text, nodes, tool)


class IniDocument(Document):
    def __init__(self, text: str, nodes, tool: str = "") -> None:
        super().__init__(text, nodes)
        if tool:
            self.tool = tool

    def entries(self) -> list[Entry]:
        out: list[Entry] = []
        for node in self.nodes:
            if isinstance(node, KeyLine):
                out.append(
                    Entry(
                        tool=self.tool,
                        key=node.key,
                        value=node.value,
                        node=node,
                        section=node.section,
                    )
                )
        return out

    def set_value(self, entry: Entry, value: str) -> "IniDocument":
        node = entry.node
        if not isinstance(node, KeyLine):
            raise TypeError("entry does not point at a key line")
        nodes = [node.with_value(value) if n is node else n for n in self.nodes]
        return IniDocument(self.text, nodes, self.tool)

    def sections(self) -> list[str]:
        return [n.name for n in self.nodes if isinstance(n, SectionLine)]

    def includes(self) -> list[str]:
        """polybar include-file / include-directory values, in file order."""
        out: list[str] = []
        for entry in self.entries():
            if entry.key in ("include-file", "include-directory") and entry.value:
                out.append(entry.value)
        return out
