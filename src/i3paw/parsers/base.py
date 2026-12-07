"""Shared document model for the four config dialects.

The contract every parser obeys:

* ``parse(text).render() == text`` byte for byte, always, for any input.
  Fidelity is a property of the parser and writer, not of carrying the source
  around: each node stores the parts of its line verbatim (leading whitespace,
  the separator, any inline comment, the line ending), so an untouched node
  regenerates its original bytes.
* Unknown keys, unknown sections, unknown directives and comments are kept
  verbatim. Nothing is ever dropped because the app does not recognise it.
* Order is preserved: nodes are rendered in file order.
* Editing replaces exactly one node and changes nothing else. The tests assert
  that a single edit produces a one-line diff.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence


@dataclass(frozen=True)
class Entry:
    """One editable setting found in a document.

    ``node`` is the parsed node itself; ``set_value`` matches on identity, so
    two entries with the same key (a duplicate) stay distinct.
    """

    tool: str
    key: str
    value: str
    node: object
    section: str | None = None
    block: tuple[str, ...] = ()
    line: int = 0

    @property
    def path(self) -> str:
        parts: list[str] = []
        if self.block:
            parts.append("/".join(self.block))
        if self.section:
            parts.append(self.section)
        parts.append(self.key)
        return ".".join(parts)


def split_lines(text: str) -> list[tuple[str, str]]:
    """Split into (content, eol) pairs, keeping CRLF and a missing final newline.

    A trailing newline produces a final ("", "") pair so that rendering the
    concatenation reproduces the input exactly.
    """
    out: list[tuple[str, str]] = []
    i = 0
    n = len(text)
    while i < n:
        j = text.find("\n", i)
        if j == -1:
            out.append((text[i:], ""))
            return out
        line = text[i:j]
        if line.endswith("\r"):
            out.append((line[:-1], "\r\n"))
        else:
            out.append((line, "\n"))
        i = j + 1
    return out


def find_comment(text: str, chars: str = "#", quotes: str = "\"'") -> int:
    """Index of the first comment character outside quotes, or -1."""
    quote = ""
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\" and i + 1 < len(text):
                i += 2
                continue
            if ch == quote:
                quote = ""
        elif ch in quotes:
            quote = ch
        elif ch in chars:
            return i
        i += 1
    return -1


class Document:
    """Base class: an ordered list of nodes that render back to the file."""

    tool = ""

    def __init__(self, text: str, nodes: Sequence[object]) -> None:
        self.text = text
        self.nodes: tuple[object, ...] = tuple(nodes)

    def render(self) -> str:
        return "".join(node.render() for node in self.nodes)  # type: ignore[attr-defined]

    def entries(self) -> list[Entry]:
        raise NotImplementedError

    def set_value(self, entry: Entry, value: str) -> "Document":
        raise NotImplementedError

    def get(self, key: str, section: str | None = None) -> str | None:
        """First value for a key, optionally inside a named section/block."""
        for entry in self.entries():
            if entry.key != key:
                continue
            if section is not None and entry.section != section:
                continue
            return entry.value
        return None

    def find(self, key: str, section: str | None = None) -> list[Entry]:
        return [
            e
            for e in self.entries()
            if e.key == key and (section is None or e.section == section)
        ]

    # -- helpers for subclasses -------------------------------------------
    def _with_nodes(self, nodes: Iterable[object]) -> "Document":
        return type(self)(self.text, list(nodes))


def replace_node(nodes: Sequence[object], target: object, new_node: object) -> list[object]:
    """Return a new node list with ``target`` (matched by identity) swapped out."""
    out: list[object] = []
    found = False
    for node in nodes:
        if node is target:
            out.append(new_node)
            found = True
        else:
            out.append(node)
    if not found:
        raise KeyError("node is not part of this document")
    return out
