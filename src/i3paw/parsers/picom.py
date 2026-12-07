"""picom config: the libconfig subset picom accepts.

picom uses libconfig, so this is not a key/value file: statements end with a
semicolon, values can be groups ``{ ... }`` or lists ``( ... )`` that span
lines, and ``rules``, ``animations`` and ``wintypes`` are nested structures
rather than flat keys. The parser keeps every byte it does not understand as
raw text, so an untouched file renders identically and those structures
survive round trips intact even before they get their own editors.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .base import Document, Entry

NAME_RE = re.compile(r"[A-Za-z0-9_.\-]+")
INCLUDE_RE = re.compile(r'@include\s+"([^"]+)"')
SCALAR_STOP = ";,})"


@dataclass(frozen=True)
class RawText:
    text: str

    def render(self) -> str:
        return self.text


@dataclass(frozen=True)
class Scalar:
    text: str

    def render(self) -> str:
        return self.text

    @property
    def value(self) -> str:
        return self.text.strip()


@dataclass(frozen=True)
class Group:
    segments: tuple[object, ...]
    open_: str = "{"
    close: str = "}"

    def render(self) -> str:
        return self.open_ + "".join(s.render() for s in self.segments) + self.close


@dataclass(frozen=True)
class ListValue:
    segments: tuple[object, ...]
    open_: str = "("
    close: str = ")"

    def render(self) -> str:
        return self.open_ + "".join(s.render() for s in self.segments) + self.close


@dataclass(frozen=True)
class Statement:
    name: str
    sep: str
    value: object
    term: str

    def render(self) -> str:
        return f"{self.name}{self.sep}{self.value.render()}{self.term}"


def _comment_end(s: str, i: int) -> int:
    if s.startswith("/*", i):
        j = s.find("*/", i + 2)
        return len(s) if j == -1 else j + 2
    if s.startswith("//", i):
        j = s.find("\n", i)
        return len(s) if j == -1 else j
    j = s.find("\n", i)
    return len(s) if j == -1 else j


def _quoted_end(s: str, i: int) -> int:
    quote = s[i]
    i += 1
    while i < len(s):
        if s[i] == "\\":
            i += 2
            continue
        if s[i] == quote:
            return i + 1
        i += 1
    return len(s)


def _value(s: str, i: int) -> tuple[object, int]:
    if i >= len(s):
        return Scalar(""), i
    ch = s[i]
    if ch == "{":
        segs, j = _segments(s, i + 1, "}")
        return Group(tuple(segs)), (j + 1 if j < len(s) else j)
    if ch == "(":
        segs, j = _segments(s, i + 1, ")")
        return ListValue(tuple(segs)), (j + 1 if j < len(s) else j)
    if ch == "[":
        # libconfig arrays use square brackets; picom uses them for exclusion lists
        segs, j = _segments(s, i + 1, "]")
        return ListValue(tuple(segs), "[", "]"), (j + 1 if j < len(s) else j)
    if ch in "\"'":
        j = _quoted_end(s, i)
        return Scalar(s[i:j]), j
    j = i
    while j < len(s):
        c = s[j]
        if c in SCALAR_STOP or c in "\n#":
            break
        if s.startswith("//", j) or s.startswith("/*", j):
            break
        j += 1
    return Scalar(s[i:j]), j


def _segments(s: str, i: int, stop: str | None) -> tuple[list[object], int]:
    out: list[object] = []
    buf: list[str] = []
    while i < len(s):
        ch = s[i]
        if stop is not None and ch == stop:
            break
        if ch in " \t\r\n":
            buf.append(ch)
            i += 1
            continue
        if ch == "#" or s.startswith("//", i) or s.startswith("/*", i):
            j = _comment_end(s, i)
            buf.append(s[i:j])
            i = j
            continue
        if ch in "\"'":
            # A quoted string is a value, never a name: inside a list it may
            # contain an = sign (a condition such as "class_g = 'Conky'").
            if buf:
                out.append(RawText("".join(buf)))
                buf = []
            j = _quoted_end(s, i)
            out.append(Scalar(s[i:j]))
            i = j
            continue
        if ch in "{([":
            # A bare group or list is a value too: rules and animations are
            # lists of groups, and each group is an item with no name.
            if buf:
                out.append(RawText("".join(buf)))
                buf = []
            value, i = _value(s, i)
            out.append(value)
            continue

        m = NAME_RE.match(s, i)
        if not m:
            buf.append(ch)
            i += 1
            continue

        j = m.end()
        k = j
        while k < len(s) and s[k] in " \t":
            k += 1
        if k < len(s) and s[k] in "=:":
            if buf:
                out.append(RawText("".join(buf)))
                buf = []
            k += 1
            # A group or list value may start on the next line
            # (``wintypes:`` then ``{`` on its own line), so the whitespace
            # after the separator belongs to the separator.
            while k < len(s) and s[k] in " \t\r\n":
                k += 1
            sep = s[j:k]
            value, i = _value(s, k)
            term = ""
            jj = i
            while jj < len(s) and s[jj] in " \t":
                jj += 1
            if jj < len(s) and s[jj] == ";":
                term = s[i: jj + 1]
                i = jj + 1
            out.append(Statement(m.group(0), sep, value, term))
            continue

        buf.append(s[i: m.end()])
        i = m.end()

    if buf:
        out.append(RawText("".join(buf)))
    return out, i


def parse(text: str) -> "PicomDocument":
    segments, _ = _segments(text, 0, None)
    return PicomDocument(text, segments)


class PicomDocument(Document):
    tool = "picom"

    def entries(self) -> list[Entry]:
        out: list[Entry] = []

        def walk(segments: tuple[object, ...] | list[object], prefix: str) -> None:
            for seg in segments:
                if not isinstance(seg, Statement):
                    continue
                path = f"{prefix}{seg.name}"
                if isinstance(seg.value, Scalar):
                    out.append(
                        Entry(
                            tool="picom",
                            key=path,
                            value=seg.value.value,
                            node=seg,
                        )
                    )
                elif isinstance(seg.value, Group):
                    walk(seg.value.segments, path + ".")
                # Lists (rules, animations) stay opaque until they get their own
                # editor in phase 3. They round-trip verbatim and their inner
                # keys must not leak into the flat entry list.

        walk(self.nodes, "")
        return out

    def set_value(self, entry: Entry, value: str) -> "PicomDocument":
        node = entry.node
        if not isinstance(node, Statement):
            raise TypeError("entry does not point at a statement")
        if not isinstance(node.value, Scalar):
            raise TypeError("only scalar statements can be set by value")
        nodes = _replace(self.nodes, node, Scalar(value))
        return PicomDocument(self.text, nodes)

    def includes(self) -> list[str]:
        return INCLUDE_RE.findall(self.text)

    def groups(self) -> list[str]:
        """Names of top-level group statements (wintypes, wintypes sub-blocks)."""
        return [
            s.name
            for s in self.nodes
            if isinstance(s, Statement) and isinstance(s.value, Group)
        ]


def _replace(segments: tuple[object, ...] | list[object], target: object, new_value: object) -> list[object]:
    out: list[object] = []
    for seg in segments:
        if seg is target:
            out.append(replace(seg, value=new_value))  # type: ignore[call-arg]
            continue
        if isinstance(seg, Statement) and isinstance(seg.value, (Group, ListValue)):
            inner = _replace(seg.value.segments, target, new_value)
            out.append(replace(seg, value=replace(seg.value, segments=tuple(inner))))
            continue
        out.append(seg)
    return out
