"""picom's window conditions, as a tree the builder can edit.

The grammar is picom's own, from ``FORMAT OF CONDITIONS`` in
``man/picom.1.adoc`` and from ``c2.c`` in picom 13::

    Condition <- Term ('||' Term)*
    Term      <- Item ('&&' Item)*
    Item      <- '!'? Target '@'? ('[' Index ']')? (Operator Pattern)?
               | '(' Condition ')'

``&&`` binds tighter than ``||``, both are left-associative, and an item may
be negated with a leading ``!``. The tree here keeps that shape so the rules
editor can show clauses and build the text back, rather than asking anyone to
type a condition string.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# The predefined targets picom documents, split by the kind of value they hold.
NUMERIC_TARGETS = (
    "x",
    "y",
    "x2",
    "y2",
    "width",
    "height",
    "widthb",
    "heightb",
    "border_width",
    "fullscreen",
    "override_redirect",
    "argb",
    "focused",
    "group_focused",
    "wmwin",
    "bounding_shaped",
    "rounded_corners",
    "urgent",
)
STRING_TARGETS = ("window_type", "name", "class_i", "class_g", "role")
TARGETS = NUMERIC_TARGETS + STRING_TARGETS

NUMERIC_OPS = ("=", ">", "<", ">=", "<=")
STRING_OPS = ("=", "*=", "^=", "%=", "~=", "?=", "*?=", "^?=", "%?=", "~?=")

TARGET_HELP = {
    "x": "Left edge of the window.",
    "y": "Top edge of the window.",
    "x2": "Right edge of the window.",
    "y2": "Bottom edge of the window.",
    "width": "Window width.",
    "height": "Window height.",
    "widthb": "Width including the border.",
    "heightb": "Height including the border.",
    "border_width": "Width of the window border.",
    "fullscreen": "Whether the window is fullscreen.",
    "override_redirect": "Whether the window is override-redirect.",
    "argb": "Whether the window has an ARGB visual.",
    "focused": "Whether the window is focused.",
    "group_focused": "Whether the window is in the focused window's group.",
    "wmwin": "Whether the window looks like a window-manager window.",
    "bounding_shaped": "Whether the window has a bounding shape.",
    "rounded_corners": "Whether the bounding shape is only rounded corners.",
    "urgent": "Whether the window is asking for attention.",
    "window_type": "Window type name, for example normal or menu.",
    "name": "Window name (_NET_WM_NAME or WM_NAME).",
    "class_i": "First value of WM_CLASS, the instance.",
    "class_g": "Second value of WM_CLASS, the general class.",
    "role": "Value of WM_WINDOW_ROLE.",
}

OP_HELP = {
    "=": "equals",
    ">": "greater than",
    "<": "less than",
    ">=": "at least",
    "<=": "at most",
    "*=": "contains",
    "^=": "starts with",
    "%=": "matches glob",
    "~=": "matches regex",
    "?=": "equals, ignoring case",
    "*?=": "contains, ignoring case",
    "^?=": "starts with, ignoring case",
    "%?=": "matches glob, ignoring case",
    "~?=": "matches regex, ignoring case",
}


class ConditionError(ValueError):
    """The condition string is not something picom would accept."""


@dataclass(frozen=True)
class Match:
    target: str
    op: str = ""
    pattern: str = ""
    negate: bool = False
    index: str | None = None
    client: bool = False


@dataclass(frozen=True)
class Junction:
    op: str  # "&&" or "||"
    items: tuple[object, ...]


Node = Match | Junction


def kind_of(target: str) -> str:
    if target in NUMERIC_TARGETS:
        return "number"
    if target in STRING_TARGETS:
        return "string"
    return "property"


def operators_for(target: str) -> tuple[str, ...]:
    return NUMERIC_OPS if kind_of(target) == "number" else STRING_OPS


def negate(op: str) -> str:
    return op[1:] if op.startswith("!") else "!" + op


_OP_CHARS = set("!<>*=^%~?")
_NAME_RE = re.compile(r"[A-Za-z0-9_.\-]+")


class _Parser:
    def __init__(self, text: str) -> None:
        self.text = text
        self.i = 0

    def error(self, message: str) -> ConditionError:
        return ConditionError(f"{message} at character {self.i}")

    def skip(self) -> None:
        while self.i < len(self.text) and self.text[self.i] in " \t\n":
            self.i += 1

    def peek(self, literal: str) -> bool:
        self.skip()
        return self.text.startswith(literal, self.i)

    def take(self, literal: str) -> bool:
        if self.peek(literal):
            self.i += len(literal)
            return True
        return False

    def condition(self) -> Node:
        items = [self.term()]
        while self.take("||"):
            items.append(self.term())
        return items[0] if len(items) == 1 else Junction("||", tuple(items))

    def term(self) -> Node:
        items = [self.item()]
        while self.take("&&"):
            items.append(self.item())
        return items[0] if len(items) == 1 else Junction("&&", tuple(items))

    def item(self) -> Node:
        self.skip()
        if self.i >= len(self.text):
            raise self.error("the condition ends where a clause should start")
        if self.take("("):
            inner = self.condition()
            if not self.take(")"):
                raise self.error("unclosed (")
            return inner
        if self.take("!"):
            node = self.item()
            if isinstance(node, Match):
                return Match(node.target, node.op, node.pattern, not node.negate, node.index, node.client)
            raise self.error("! cannot negate a group; negate the clauses inside it")
        return self.match()

    def match(self) -> Match:
        self.skip()
        found = _NAME_RE.match(self.text, self.i)
        if not found:
            raise self.error("expected a target name")
        target = found.group(0)
        self.i = found.end()
        client = self.take("@")
        index = None
        if self.take("["):
            self.skip()
            start = self.i
            while self.i < len(self.text) and self.text[self.i] != "]":
                self.i += 1
            if self.i >= len(self.text):
                raise self.error("unclosed [")
            index = self.text[start:self.i].strip()
            self.i += 1
        self.skip()
        if self.i < len(self.text) and self.text[self.i] in _OP_CHARS:
            start = self.i
            while self.i < len(self.text) and self.text[self.i] in _OP_CHARS:
                self.i += 1
            op = self.text[start:self.i]
            if op.startswith("!"):
                neg = True
                op = op[1:]
            else:
                neg = False
            if op not in NUMERIC_OPS and op not in STRING_OPS:
                raise self.error(f"{op!r} is not an operator picom knows")
            pattern = self.pattern()
            return Match(target, ("!" if neg else "") + op, pattern, False, index, client)
        return Match(target, "", "", False, index, client)

    def pattern(self) -> str:
        self.skip()
        if self.i >= len(self.text):
            raise self.error("expected a value after the operator")
        ch = self.text[self.i]
        if ch in "\"'":
            quote = ch
            self.i += 1
            out: list[str] = []
            while self.i < len(self.text):
                c = self.text[self.i]
                if c == "\\" and self.i + 1 < len(self.text):
                    out.append(self.text[self.i : self.i + 2])
                    self.i += 2
                    continue
                if c == quote:
                    self.i += 1
                    return _unescape("".join(out))
                out.append(c)
                self.i += 1
            raise self.error("unclosed quote")
        start = self.i
        while self.i < len(self.text):
            c = self.text[self.i]
            if c in " \t\n&|)" or c in _OP_CHARS:
                break
            self.i += 1
        if start == self.i:
            raise self.error("expected a value after the operator")
        return self.text[start:self.i]


def _unescape(value: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(value):
        if value[i] == "\\" and i + 1 < len(value):
            nxt = value[i + 1]
            out.append({"n": "\n", "t": "\t", '"': '"', "'": "'", "\\": "\\"}.get(nxt, nxt))
            i += 2
            continue
        out.append(value[i])
        i += 1
    return "".join(out)


def parse(text: str) -> Node:
    parser = _Parser(text or "")
    parser.skip()
    if parser.i >= len(parser.text):
        raise ConditionError("the condition is empty")
    node = parser.condition()
    parser.skip()
    if parser.i < len(parser.text):
        raise parser.error("trailing text after the condition")
    return node


def _quote(pattern: str) -> str:
    return '"' + pattern.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render(node: Node, *, top: bool = True) -> str:
    if isinstance(node, Match):
        text = ("!" if node.negate else "") + node.target
        if node.client:
            text += "@"
        if node.index is not None:
            text += f"[{node.index}]"
        if node.op:
            text += f" {node.op} "
            pattern = node.pattern
            if kind_of(node.target) == "number":
                # picom refuses a quoted number for a numeric target, so a
                # value typed with quotes around it is written bare.
                pattern = pattern.strip().strip("\"'").strip()
                if re.fullmatch(r"-?\d+", pattern) or pattern.lower() in ("true", "false"):
                    text += pattern
                else:
                    text += _quote(node.pattern)
            else:
                text += _quote(pattern)
        return text
    inner = f" {node.op} ".join(render(item, top=False) for item in node.items)
    return inner if top and len(node.items) == 1 else (inner if top else f"({inner})")


def clauses(node: Node) -> list[Match]:
    if isinstance(node, Match):
        return [node]
    out: list[Match] = []
    for item in node.items:
        out.extend(clauses(item))
    return out


def check(node: Node) -> list[str]:
    """What picom would refuse, stated in words."""
    problems: list[str] = []
    for match in clauses(node):
        if not match.target:
            problems.append("a clause has no target")
            continue
        if match.op:
            op = match.op[1:] if match.op.startswith("!") else match.op
            if op not in NUMERIC_OPS and op not in STRING_OPS:
                problems.append(f"{match.target}: {op} is not an operator picom knows")
            elif kind_of(match.target) == "number" and op not in NUMERIC_OPS:
                problems.append(f"{match.target}: {op} is a text operator and this target holds a number")
            elif kind_of(match.target) == "string" and op not in STRING_OPS:
                problems.append(f"{match.target}: {op} is a number operator and this target holds text")
            if kind_of(match.target) == "number" and match.pattern.strip():
                bare = match.pattern.strip().strip("\"'").strip()
                # picom reads true and false as 1 and 0 for a numeric target.
                if not re.fullmatch(r"-?\d+", bare) and bare.lower() not in ("true", "false"):
                    problems.append(
                        f"{match.target}: picom wants a whole number here, not {match.pattern!r}"
                    )
            if op in ("~=", "~?=") and match.pattern:
                try:
                    re.compile(match.pattern)
                except re.error as error:
                    problems.append(f"{match.target}: the regex will not compile: {error}")
    return problems


def problems_in(text: str) -> list[str]:
    try:
        node = parse(text)
    except ConditionError as error:
        return [str(error)]
    return check(node)
