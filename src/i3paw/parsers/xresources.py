"""X resources: ``name: value`` lines, kept exactly as they were written.

X resources are read by ``xrdb``, which pipes the file through ``cpp`` first, so a
file can hold ``#include`` and ``#define`` as well as resources. This parser
understands the resource lines and keeps everything else byte for byte:

* a line whose first non-space character is ``!`` is a comment;
* a line starting with ``#`` is a cpp directive (``#include``, ``#define``), kept
  verbatim and reported, never edited;
* a line that ends with a backslash continues on the next line, so both lines are
  kept verbatim and the pair is reported as not editable rather than guessed at;
* ``name: value`` is one resource. The name ends at the first colon, and the
  spacing around the colon is preserved.

Later lines win: ``xrdb`` applies a file top to bottom, so ``get`` returns the
last definition of a name, and that is the line an edit replaces.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .base import Document, Entry, split_lines

RESOURCE_RE = re.compile(
    r"^(?P<prefix>[ \t]*)(?P<name>[^:!\\]+?)(?P<sep>[ \t]*:[ \t]*)(?P<value>.*)$"
)


@dataclass(frozen=True)
class RawLine:
    text: str
    eol: str

    def render(self) -> str:
        return self.text + self.eol


@dataclass(frozen=True)
class ResourceLine:
    prefix: str
    name: str
    sep: str
    value: str
    suffix: str
    eol: str

    def render(self) -> str:
        return f"{self.prefix}{self.name}{self.sep}{self.value}{self.suffix}{self.eol}"

    def with_value(self, value: str) -> "ResourceLine":
        return replace(self, value=value)


@dataclass(frozen=True)
class DirectiveLine:
    """A cpp line: ``#include``, ``#define``, ``#if`` and friends."""

    text: str
    eol: str

    def render(self) -> str:
        return self.text + self.eol


class XresourcesDocument(Document):
    tool = "xresources"

    def entries(self) -> list[Entry]:
        out: list[Entry] = []
        for index, node in enumerate(self.nodes):
            if isinstance(node, ResourceLine):
                out.append(
                    Entry(
                        tool=self.tool,
                        key=node.name.strip(),
                        value=node.value.strip(),
                        node=node,
                        line=index,
                    )
                )
        return out

    def directives(self) -> list[str]:
        return [node.text.strip() for node in self.nodes if isinstance(node, DirectiveLine)]

    def find(self, name: str) -> ResourceLine | None:
        found: ResourceLine | None = None
        for node in self.nodes:
            if isinstance(node, ResourceLine) and node.name.strip() == name:
                found = node
        return found

    def find_all(self, name: str) -> list[ResourceLine]:
        return [
            node
            for node in self.nodes
            if isinstance(node, ResourceLine) and node.name.strip() == name
        ]

    def get(self, name: str) -> str | None:
        node = self.find(name)
        return None if node is None else node.value.strip()

    def names(self) -> list[str]:
        seen: list[str] = []
        for node in self.nodes:
            if isinstance(node, ResourceLine) and node.name.strip() not in seen:
                seen.append(node.name.strip())
        return seen

    def set(self, name: str, value: str) -> "XresourcesDocument":
        """One resource set: the last line that defines it, or a new line."""
        node = self.find(name)
        if node is not None:
            nodes = [item.with_value(value) if item is node else item for item in self.nodes]
            return type(self)(self.text, nodes)
        nodes = list(self.nodes)
        if nodes and getattr(nodes[-1], "eol", "\n") == "":
            nodes[-1] = replace(nodes[-1], eol="\n")
        nodes.append(ResourceLine("", name, ":", f" {value}", "", "\n"))
        return type(self)(self.text, nodes)


def parse_xresources(text: str) -> XresourcesDocument:
    nodes: list[object] = []
    continued = False
    for content, eol in split_lines(text):
        stripped = content.strip()
        if continued:
            nodes.append(RawLine(content, eol))
            continued = content.rstrip().endswith("\\")
            continue
        if not stripped:
            nodes.append(RawLine(content, eol))
            continue
        if stripped.startswith("!"):
            nodes.append(RawLine(content, eol))
            continue
        if stripped.startswith("#"):
            nodes.append(DirectiveLine(content, eol))
            continue
        if content.rstrip().endswith("\\"):
            nodes.append(RawLine(content, eol))
            continued = True
            continue
        match = RESOURCE_RE.match(content)
        if match:
            value = match.group("value")
            head = value.rstrip(" \t")
            nodes.append(
                ResourceLine(
                    match.group("prefix"),
                    match.group("name"),
                    match.group("sep"),
                    head,
                    value[len(head) :],
                    eol,
                )
            )
            continue
        nodes.append(RawLine(content, eol))
    return XresourcesDocument(text, nodes)


def parse(text: str) -> XresourcesDocument:
    return parse_xresources(text)


__all__ = [
    "DirectiveLine",
    "RawLine",
    "ResourceLine",
    "XresourcesDocument",
    "parse",
    "parse_xresources",
]
