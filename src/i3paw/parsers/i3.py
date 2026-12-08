"""i3 config: line-oriented directives, blocks, comments, includes.

Two things read out of i3's own parser rather than assumed:

* There are no inline comments. i3's config parser only treats a line as a
  comment when its first character is ``#`` (src/config_parser.c: ``const bool
  comment = (key[0] == '#')``). So ``background #1e1e2e`` is a colour, and
  ``gaps inner 10  # note`` would give i3 the arguments ``10 # note``. This
  parser keeps the same rule, which is what makes colours survive.
* ``exec --no-startup-id gaps inner 10`` must not register as a ``gaps``
  directive: the first token decides the directive name, so it is ``exec``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .base import Document, Entry, split_lines

TOKEN_RE = re.compile(r"^\s*(\S+)")


@dataclass(frozen=True)
class RawLine:
    text: str
    eol: str

    def render(self) -> str:
        return self.text + self.eol


@dataclass(frozen=True)
class Directive:
    prefix: str
    name: str
    sep: str
    args: str
    suffix: str
    eol: str
    block: tuple[str, ...]
    kind: str  # "directive" | "block_open"

    def render(self) -> str:
        return f"{self.prefix}{self.name}{self.sep}{self.args}{self.suffix}{self.eol}"

    def with_args(self, args: str) -> "Directive":
        sep = self.sep
        if not sep and args:
            sep = " "
        if not args:
            sep = ""
        return replace(self, args=args, sep=sep)


def _split_comment(line: str) -> tuple[str, str]:
    idx = find_comment(line, "#")
    if idx == -1:
        return line, ""
    return line[:idx], line[idx:]


def parse(text: str) -> "I3Document":
    nodes: list[object] = []
    stack: list[str] = []

    for content, eol in split_lines(text):
        stripped = content.strip()

        if not stripped or stripped.startswith("#"):
            nodes.append(RawLine(content, eol))
            continue

        if stripped == "}":
            if stack:
                stack.pop()
            nodes.append(RawLine(content, eol))
            continue

        if stripped.endswith("{"):
            label = stripped[:-1].strip()
            nodes.append(
                Directive(
                    prefix=content[: len(content) - len(content.lstrip())],
                    name=label,
                    sep=" " if label else "",
                    args="{",
                    suffix="",
                    eol=eol,
                    block=tuple(stack),
                    kind="block_open",
                )
            )
            stack.append(label)
            continue

        m = TOKEN_RE.match(content)
        if not m:
            nodes.append(RawLine(content, eol))
            continue

        name = m.group(1)
        after = content[m.end():]
        sep = after[: len(after) - len(after.lstrip())]
        args = after.strip()
        nodes.append(
            Directive(
                prefix=content[: m.start(1)],
                name=name,
                sep=sep if args else "",
                args=args,
                suffix="",
                eol=eol,
                block=tuple(stack),
                kind="directive",
            )
        )

    return I3Document(text, nodes)


class I3Document(Document):
    tool = "i3"

    def entries(self) -> list[Entry]:
        out: list[Entry] = []
        for node in self.nodes:
            if isinstance(node, Directive) and node.kind == "directive":
                out.append(
                    Entry(
                        tool="i3",
                        key=node.name,
                        value=node.args,
                        node=node,
                        block=node.block,
                    )
                )
        return out

    def set_value(self, entry: Entry, value: str) -> "I3Document":
        node = entry.node
        if not isinstance(node, Directive):
            raise TypeError("entry does not point at a directive")
        nodes = [node.with_args(value) if n is node else n for n in self.nodes]
        return I3Document(self.text, nodes)

    def includes(self) -> list[str]:
        """Paths from ``include`` directives, in file order."""
        return [e.value for e in self.entries() if e.key == "include" and e.value]

    def bindings(self) -> list[Entry]:
        return [
            e
            for e in self.entries()
            if e.key in ("bindsym", "bindcode", "bind")
        ]

def insert_directive(doc: "I3Document", name: str, args: str) -> "I3Document":
    """Add a directive line, before any block, so it lands at the top level.

    Appending to the end of the file would land inside a trailing ``bar { }``
    or ``mode { }`` block and change its meaning, so the new line goes just
    before the first block opener.
    """
    new = Directive(
        prefix="",
        name=name,
        sep=" " if args else "",
        args=args,
        suffix="",
        eol="\n",
        block=(),
        kind="directive",
    )
    nodes = list(doc.nodes)
    for index, node in enumerate(nodes):
        if isinstance(node, Directive) and node.kind == "block_open":
            nodes.insert(index, new)
            return I3Document(doc.text, nodes)
    if nodes and isinstance(nodes[-1], RawLine) and nodes[-1].text == "" and nodes[-1].eol == "":
        nodes.insert(len(nodes) - 1, new)
    else:
        nodes.append(new)
    return I3Document(doc.text, nodes)


def _block_span(nodes: list[object], path: tuple[str, ...]) -> tuple[int, int | None] | None:
    """The opening and closing index of the block at ``path``, or None."""
    for index, node in enumerate(nodes):
        if (
            isinstance(node, Directive)
            and node.kind == "block_open"
            and node.name == path[-1]
            and node.block == path[:-1]
        ):
            depth = 0
            for close in range(index, len(nodes)):
                inner = nodes[close]
                if isinstance(inner, Directive) and inner.kind == "block_open":
                    depth += 1
                elif isinstance(inner, RawLine) and inner.text.strip() == "}":
                    depth -= 1
                    if depth == 0:
                        return index, close
            return index, None
    return None


def insert_in_block(doc: "I3Document", block, name: str, args: str) -> "I3Document":
    """Add a directive inside a block, creating the block when the file has none.

    ``block`` is one name, or a path of names for a section inside a block: a bar
    colour lives in ``bar { colors { ... } }``, so a config whose bar has no
    colours section gets one instead of being told it cannot hold the colour.
    A block the file does not have at all is created at the end of the file, so a
    config with no ``bar { }`` can still be given a bar from the page. Everything
    that appears this way is a new line in the diff, and nothing that already
    exists is moved or rewritten.
    """
    path = (block,) if isinstance(block, str) else tuple(block)
    nodes: list[object] = list(doc.nodes)
    for level in range(1, len(path) + 1):
        part = path[:level]
        if _block_span(nodes, part) is not None:
            continue
        indent = "    " * (level - 1)
        opener = Directive(indent, part[-1], " ", "{", "", "\n", part[:-1], "block_open")
        closer = RawLine(f"{indent}}}", "\n")
        parent = _block_span(nodes, part[:-1]) if level > 1 else None
        if parent is not None:
            if parent[1] is None:
                raise KeyError(f"the {' '.join(part[:-1])} block is never closed")
            nodes[parent[1]:parent[1]] = [opener, closer]
            continue
        if nodes:
            last = nodes[-1]
            if not getattr(last, "eol", "\n"):
                nodes[-1] = replace(last, eol="\n")
            tail = nodes[-1]
            if not (isinstance(tail, RawLine) and not tail.text.strip()):
                nodes.append(RawLine("", "\n"))
        nodes.extend([opener, closer])
    span = _block_span(nodes, path)
    if span is None or span[1] is None:
        raise KeyError(f"the {' '.join(path)} block is never closed")
    nodes.insert(
        span[1],
        Directive("    " * len(path), name, " " if args else "", args, "", "\n", path, "directive"),
    )
    return I3Document(doc.text, nodes)


def delete_node(doc: "I3Document", node: object) -> "I3Document":
    """Remove one directive line, leaving everything else untouched."""
    nodes = [n for n in doc.nodes if n is not node]
    if len(nodes) == len(doc.nodes):
        raise KeyError("node is not part of this document")
    return I3Document(doc.text, nodes)
