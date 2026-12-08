"""The rasi dialect: rofi's theme format, and the only one here that is not INI.

The contract is the same as the other parsers (see :mod:`.base`):
``parse(text).render() == text`` byte for byte for any input, unknown properties
and selectors are kept verbatim, order is preserved, and an edit changes exactly
one line.

What the format is, read from rofi's own lexer and parser rather than recalled
(``lexer/theme-lexer.l`` and ``lexer/theme-parser.y``, branch ``next``):

* Comments are C style, and ``/* ... */`` **nests**: the lexer counts depth, so
  ``/* a /* b */ c */`` is one comment. ``//`` runs to the end of the line. Both
  are matched in every lexer state, but a quoted string is lexed as a single
  token, so ``url("http://example/x")`` keeps its slashes.
* A file is a list of sections: ``* { ... }`` for the defaults,
  ``element { ... }``, ``#mainbox { ... }``, ``element-text { ... }``,
  ``configuration { ... }``, and ``@media ( type: value ) { ... }``. A section
  holds properties (``name: value;``) and, rarely, another section.
* Property names are ``[[:alnum:]-]+``. Inside a section the lexer rewrites the
  single name ``color`` to ``text-color``, so a file that says ``color: #fff``
  reads as ``text-color``; this parser reports the property as ``text-color``
  and remembers the name the file used, so editing it keeps the file's word.
* ``@import "file"`` and ``?import "file"`` are handled inside the lexer and
  need no trailing semicolon. ``@theme "name"`` is a reset: the parser throws
  away everything parsed before it (``t_entry_list_included: ... T_RESET_THEME
  t_entry_list``), which is why a property written above ``@theme`` in
  ``config.rasi`` has no effect. :func:`effective_nodes` models that.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Sequence

from .base import Document, Entry

# Characters that never belong to a bare word. ``-`` and ``_`` do belong to one,
# because property and element names are full of them (``background-color``).
PUNCT = set("{}:;,.()[]#@*+/%$?")

WHITESPACE = " \t\f\v"

#: The single property name rofi's lexer renames inside a section.
COLOR_ALIAS = "color"
COLOR_TARGET = "text-color"


@dataclass(frozen=True)
class Token:
    kind: str  # 'ws' | 'nl' | 'comment' | 'string' | 'word' | 'punct'
    text: str
    line: int

    @property
    def is_trivia(self) -> bool:
        return self.kind in ("ws", "nl", "comment")


def tokenize(text: str) -> list[Token]:
    """Split into tokens that between them cover every byte of the input.

    Whitespace never spans a newline: a run of spaces is one ``ws`` token and
    each line ending is one ``nl`` token, so "the rest of this line" is a
    question with an exact answer.
    """
    out: list[Token] = []
    i = 0
    line = 1
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in WHITESPACE:
            j = i
            while j < n and text[j] in WHITESPACE:
                j += 1
            out.append(Token("ws", text[i:j], line))
            i = j
            continue
        if ch in "\r\n":
            if text.startswith("\r\n", i):
                out.append(Token("nl", "\r\n", line))
                i += 2
            else:
                out.append(Token("nl", ch, line))
                i += 1
            line += 1
            continue
        if text.startswith("//", i):
            j = text.find("\n", i)
            if j == -1:
                j = n
            out.append(Token("comment", text[i:j], line))
            i = j
            continue
        if text.startswith("/*", i):
            j = i + 2
            depth = 1
            while j < n and depth:
                if text.startswith("/*", j):
                    depth += 1
                    j += 2
                elif text.startswith("*/", j):
                    depth -= 1
                    j += 2
                else:
                    if text[j] == "\n":
                        line += 1
                    j += 1
            out.append(Token("comment", text[i:j], line))
            i = j
            continue
        if ch in "\"'":
            quote = ch
            j = i + 1
            while j < n:
                c = text[j]
                if c == "\\" and j + 1 < n:
                    if text[j + 1] == "\n":
                        line += 1
                    j += 2
                    continue
                if c == quote:
                    j += 1
                    break
                if c == "\n":
                    line += 1
                j += 1
            out.append(Token("string", text[i:j], line))
            i = j
            continue
        if ch in PUNCT:
            out.append(Token("punct", ch, line))
            i += 1
            continue
        j = i
        while (
            j < n
            and text[j] not in WHITESPACE
            and text[j] not in "\r\n"
            and text[j] not in PUNCT
            and text[j] not in "\"'"
        ):
            j += 1
        out.append(Token("word", text[i:j], line))
        i = j
    return out


# -- nodes ------------------------------------------------------------------


@dataclass(frozen=True)
class Trivia:
    """Whitespace or a comment, kept exactly as written."""

    text: str

    def render(self) -> str:
        return self.text


@dataclass(frozen=True)
class Statement:
    """``@import "file"``, ``?import "file"`` or ``@theme "name"``."""

    head: str  # '@import', '?import' or '@theme'
    sep: str  # whitespace between the keyword and the target
    target: str  # the target as written, quotes included
    tail: str  # anything else on the line, a ';' included
    line: int = 0

    @property
    def kind(self) -> str:
        return "theme" if self.head == "@theme" else "import"

    @property
    def name(self) -> str:
        """The target without its quotes."""
        text = self.target.strip()
        if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
            return text[1:-1]
        return text

    @property
    def optional(self) -> bool:
        return self.head == "?import"

    def render(self) -> str:
        return f"{self.head}{self.sep}{self.target}{self.tail}"


@dataclass(frozen=True)
class Declaration:
    """One ``name: value;`` inside a section."""

    name: str  # the property name as the file spells it
    sep: str  # ':' plus the whitespace after it
    value: str  # the value, exactly as written
    tail: str  # ';' plus anything else on the line
    selector: tuple[str, ...] = ()
    line: int = 0
    terminated: bool = True

    @property
    def key(self) -> str:
        """The property name rofi reads: ``color`` in a section is ``text-color``."""
        return COLOR_TARGET if self.name == COLOR_ALIAS else self.name

    def with_value(self, value: str) -> "Declaration":
        return replace(self, value=value, tail=self.tail if self.tail.strip().startswith(";") else ";")

    def render(self) -> str:
        return f"{self.name}{self.sep}{self.value}{self.tail}"


@dataclass(frozen=True)
class Section:
    """``selector { ... }``, including ``* { }``, ``configuration { }`` and ``@media``."""

    head: str  # the selector as written, e.g. 'window' or '@media ( enabled: true )'
    sep: str  # whitespace between the selector and '{'
    open: str  # '{'
    body: tuple[object, ...] = ()
    close: str = "}"
    line: int = 0

    @property
    def selector(self) -> tuple[str, ...]:
        """The selector split into its path parts, whitespace collapsed."""
        text = " ".join(self.head.split())
        if text.startswith("@"):
            return (text,)
        return tuple(part for part in text.split() if part)

    @property
    def name(self) -> str:
        return " ".join(self.selector)

    def declarations(self) -> list[Declaration]:
        return [node for node in self.body if isinstance(node, Declaration)]

    def render(self) -> str:
        return f"{self.head}{self.sep}{self.open}{''.join(n.render() for n in self.body)}{self.close}"


def _is_section_start(tokens: Sequence[Token], i: int) -> bool:
    """True when the next structural token is '{' rather than ';'.

    Only brackets count: a ':' inside ``@media ( min-width: 1000px )`` is not a
    property separator, and a ';' inside a value would not end anything.
    """
    depth = 0
    while i < len(tokens):
        token = tokens[i]
        if token.kind == "punct":
            if token.text in "([":
                depth += 1
            elif token.text in ")]":
                depth = max(0, depth - 1)
            elif depth == 0 and token.text == "{":
                return True
            elif depth == 0 and token.text in ";}":
                return False
        i += 1
    return False


class _Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.i = 0

    # -- helpers ----------------------------------------------------------
    def _trivia(self) -> list[object]:
        out: list[object] = []
        run: list[str] = []
        while self.i < len(self.tokens) and self.tokens[self.i].is_trivia:
            token = self.tokens[self.i]
            run.append(token.text)
            self.i += 1
            if token.kind == "nl" or (token.kind == "comment" and "\n" in token.text):
                out.append(Trivia("".join(run)))
                run = []
        if run:
            out.append(Trivia("".join(run)))
        return out

    def _text_until(self, stop: set[str]) -> str:
        """Concatenate tokens up to (not including) a punct in ``stop``."""
        parts: list[str] = []
        while self.i < len(self.tokens):
            token = self.tokens[self.i]
            if token.kind == "punct" and token.text in stop:
                break
            parts.append(token.text)
            self.i += 1
        return "".join(parts)

    # -- grammar ----------------------------------------------------------
    def parse_container(self, top: bool) -> tuple[object, ...]:
        nodes: list[object] = []
        while self.i < len(self.tokens):
            token = self.tokens[self.i]
            if token.is_trivia:
                nodes.extend(self._trivia())
                continue
            if not top and token.kind == "punct" and token.text == "}":
                break
            if top and token.kind == "punct" and token.text == "}":
                # A stray closing brace: keep it, and keep going.
                nodes.append(Trivia(token.text))
                self.i += 1
                continue
            if token.kind == "punct" and token.text in "@?":
                # Only @media takes a block: @import, ?import and @theme are
                # handled inside rofi's lexer and need no semicolon, which is why
                # they are read as statements rather than guessed at from a '{'.
                if token.text == "@" and self._keyword() == "media" and _is_section_start(self.tokens, self.i):
                    nodes.append(self._section())
                else:
                    nodes.append(self._statement())
                continue
            if _is_section_start(self.tokens, self.i):
                nodes.append(self._section())
                continue
            # A declaration outside any section is still parsed as one: rofi
            # rejects it, and the check has to be able to name it.
            nodes.append(self._declaration())
        return tuple(nodes)

    def _keyword(self) -> str:
        """The word after the '@' at the cursor, lowercased."""
        index = self.i + 1
        if index < len(self.tokens) and self.tokens[index].kind == "word":
            return self.tokens[index].text.lower()
        return ""

    def _section(self) -> Section:
        line = self.tokens[self.i].line
        head_parts: list[str] = []
        while self.i < len(self.tokens):
            token = self.tokens[self.i]
            if token.kind == "punct" and token.text == "{":
                break
            head_parts.append(token.text)
            self.i += 1
        raw_head = "".join(head_parts)
        head = raw_head.rstrip(WHITESPACE)
        sep = raw_head[len(head):]
        open_token = self.tokens[self.i]
        self.i += 1
        body = self.parse_container(top=False)
        close = ""
        if self.i < len(self.tokens) and self.tokens[self.i].kind == "punct" and self.tokens[self.i].text == "}":
            close = "}"
            self.i += 1
        return Section(head=head, sep=sep, open=open_token.text, body=body, close=close, line=line)

    def _statement(self) -> Statement:
        line = self.tokens[self.i].line
        head = self.tokens[self.i].text  # '@'
        self.i += 1
        if self.i < len(self.tokens) and self.tokens[self.i].kind == "word":
            head += self.tokens[self.i].text
            self.i += 1
        sep_parts: list[str] = []
        while self.i < len(self.tokens) and self.tokens[self.i].kind == "ws":
            sep_parts.append(self.tokens[self.i].text)
            self.i += 1
        target = ""
        if self.i < len(self.tokens) and self.tokens[self.i].kind == "string":
            target = self.tokens[self.i].text
            self.i += 1
        tail = self._rest_of_line()
        return Statement(head=head, sep="".join(sep_parts), target=target, tail=tail, line=line)

    def _rest_of_line(self) -> str:
        """Whatever follows on the same line, stopping at a brace.

        A ``}`` cannot be part of a declaration or a statement: it closes the
        section, so it is left for the container to read. A one-line section
        (``window { width: 1px; }``) is the case that makes this matter.
        """
        parts: list[str] = []
        while self.i < len(self.tokens):
            token = self.tokens[self.i]
            if token.kind == "nl":
                break
            if token.kind == "punct" and token.text in "{}":
                break
            if token.kind == "comment" and "\n" in token.text:
                break
            parts.append(token.text)
            self.i += 1
        return "".join(parts)

    def _declaration(self) -> object:
        line = self.tokens[self.i].line
        name = self._text_until({":", ";", "}"}).strip(WHITESPACE)
        if self.i >= len(self.tokens) or self.tokens[self.i].text != ":":
            # No separator: hand the line back as raw text.
            return Trivia(name + self._rest_of_line())
        self.i += 1  # the ':'
        sep = ":"
        while self.i < len(self.tokens) and self.tokens[self.i].kind == "ws":
            sep += self.tokens[self.i].text
            self.i += 1
        value_parts: list[str] = []
        depth = 0
        terminated = False
        while self.i < len(self.tokens):
            token = self.tokens[self.i]
            if token.kind == "punct":
                if token.text in "([":
                    depth += 1
                elif token.text in ")]":
                    depth = max(0, depth - 1)
                elif depth == 0 and token.text == ";":
                    terminated = True
                    break
                elif depth == 0 and token.text in "}":
                    break
            if token.kind == "nl" and depth == 0:
                break
            value_parts.append(token.text)
            self.i += 1
        tail = self._rest_of_line()
        value = "".join(value_parts).rstrip(WHITESPACE)
        # trailing spaces before the ';' stay with the tail so the bytes survive
        trailing = "".join(value_parts)[len(value):]
        return Declaration(
            name=name,
            sep=sep,
            value=value,
            tail=trailing + tail,
            line=line,
            terminated=terminated,
        )

class RasiDocument(Document):
    """A parsed rasi file."""

    tool = "rofi"

    def __init__(self, text: str, nodes: Sequence[object]) -> None:
        super().__init__(text, nodes)

    # -- reading ----------------------------------------------------------
    def sections(self) -> list[Section]:
        return [node for node in self.nodes if isinstance(node, Section)]

    def section_names(self) -> list[str]:
        return [section.name for section in self.sections()]

    def section(self, selector: str) -> Section | None:
        """The last section with this selector: rofi merges duplicates, last wins."""
        wanted = " ".join(selector.split())
        found = None
        for node in self.sections():
            if node.name == wanted:
                found = node
        return found

    def declarations(self, selector: str | None = None) -> list[Declaration]:
        out: list[Declaration] = []
        for node in self.nodes:
            if not isinstance(node, Section):
                continue
            if selector is not None and node.name != " ".join(selector.split()):
                continue
            for child in node.body:
                if isinstance(child, Declaration):
                    out.append(child)
                elif isinstance(child, Section):
                    out.extend(
                        d for d in child.declarations() if selector is None or True
                    )
        return out

    def entries(self) -> list[Entry]:
        out: list[Entry] = []
        for node in self.nodes:
            if not isinstance(node, Section):
                continue
            for child in node.body:
                if isinstance(child, Declaration):
                    out.append(
                        Entry(
                            tool=self.tool,
                            key=child.key,
                            value=child.value.strip(),
                            node=child,
                            section=node.name,
                            line=child.line,
                        )
                    )
        return out

    def set_value(self, entry: Entry, value: str) -> "RasiDocument":
        node = entry.node
        if not isinstance(node, Declaration):
            raise TypeError("entry does not point at a declaration")
        return RasiDocument(self.text, _replace_declaration(self.nodes, node, value))

    def imports(self) -> list[Statement]:
        return [
            node
            for node in self.nodes
            if isinstance(node, Statement) and node.target
        ]

    def statements(self) -> list[Statement]:
        return [node for node in self.nodes if isinstance(node, Statement)]

    def last_theme_index(self) -> int | None:
        found = None
        for index, node in enumerate(self.nodes):
            if isinstance(node, Statement) and node.kind == "theme":
                found = index
        return found

    def duplicate_properties(self) -> list[tuple[str, str]]:
        """(selector, property) pairs a file sets more than once.

        rofi keeps the last one, so the earlier ones are dead text.
        """
        seen: dict[tuple[str, str], int] = {}
        for node in self.nodes:
            if not isinstance(node, Section):
                continue
            for child in node.body:
                if isinstance(child, Declaration):
                    key = (node.name, child.key)
                    seen[key] = seen.get(key, 0) + 1
        return [key for key, count in seen.items() if count > 1]

    def render(self) -> str:
        return "".join(node.render() for node in self.nodes)


def _replace_declaration(
    nodes: Sequence[object], target: Declaration, value: str
) -> list[object]:
    out: list[object] = []
    for node in nodes:
        if isinstance(node, Section):
            out.append(replace(node, body=tuple(_replace_declaration(node.body, target, value))))
        elif node is target:
            out.append(target.with_value(value))
        else:
            out.append(node)
    return out


# -- editing helpers used by the session -------------------------------------


def _indent_of(body: Sequence[object]) -> str:
    """The whitespace the last declaration in a body starts with."""
    last = None
    for node in body:
        if isinstance(node, Declaration):
            last = node
    if last is None:
        return "    "
    for index, node in enumerate(body):
        if node is last and index:
            previous = body[index - 1]
            if isinstance(previous, Trivia) and "\n" in previous.text:
                tail = previous.text.rsplit("\n", 1)[-1]
                if tail.strip() == "":
                    return tail or "    "
    return "    "


def _append_to_body(body: Sequence[object], declaration: Declaration) -> tuple[object, ...]:
    """Put a declaration before the section's closing brace, on its own line."""
    body = tuple(body)
    trailing = body[-1] if body and isinstance(body[-1], Trivia) else None
    head = body[:-1] if trailing else body
    newline = "\n"
    if trailing is not None and trailing.text.endswith("\r\n"):
        newline = "\r\n"
    elif trailing is not None and "\r\n" in trailing.text:
        newline = "\r\n"
    before = trailing.text if trailing is not None else newline
    if before and not before.endswith("\n"):
        before += newline
    indent = _indent_of(body)
    return head + (
        Trivia(before + indent),
        declaration,
        Trivia(newline),
    )


def _line_ending(nodes: Sequence[object]) -> str:
    """The line ending the file already uses, so a new line matches it."""
    for node in nodes:
        text = getattr(node, "text", "")
        if "\r\n" in text:
            return "\r\n"
        if "\n" in text:
            return "\n"
    return "\n"


def _new_section(selector: str, declaration: Declaration, newline: str) -> Section:
    return Section(
        head=" ".join(selector.split()),
        sep=" ",
        open="{",
        body=(Trivia(newline + "    "), declaration, Trivia(newline)),
        close="}",
    )


def add_declaration(
    nodes: Sequence[object],
    selector: str,
    name: str,
    value: str,
    *,
    sep: str = ": ",
) -> list[object]:
    """Return new nodes with ``selector { name: value; }`` set.

    An existing section after the last ``@theme`` gets the property appended to
    it. Anything above a ``@theme`` is discarded by rofi's parser, so when the
    only section with this selector sits there, a second one is written below the
    theme instead of editing dead text.
    """
    wanted = " ".join(selector.split())
    nodes = list(nodes)
    theme_at = None
    for index, node in enumerate(nodes):
        if isinstance(node, Statement) and node.kind == "theme":
            theme_at = index
    search_from = 0 if theme_at is None else theme_at + 1

    for index in range(len(nodes) - 1, search_from - 1, -1):
        node = nodes[index]
        if isinstance(node, Section) and node.name == wanted:
            declaration = Declaration(name=name, sep=sep, value=value, tail=";")
            nodes[index] = replace(node, body=_append_to_body(node.body, declaration))
            return nodes

    newline = _line_ending(nodes)
    declaration = Declaration(name=name, sep=sep, value=value, tail=";")
    section = _new_section(wanted, declaration, newline)
    if theme_at is None:
        anchor = len(nodes)
        # A trailing newline at the end of the file stays at the end of the file.
        if nodes and isinstance(nodes[-1], Trivia) and nodes[-1].text.endswith("\n"):
            anchor -= 1
    else:
        anchor = theme_at + 1
    return nodes[:anchor] + [Trivia(newline), section, Trivia(newline)] + nodes[anchor:]


def set_value_in_nodes(nodes: Sequence[object], target: Declaration, value: str) -> list[object]:
    return _replace_declaration(nodes, target, value)


def parse(text: str) -> RasiDocument:
    parser = _Parser(tokenize(text))
    return RasiDocument(text, parser.parse_container(top=True))


def effective_nodes(doc: RasiDocument) -> list[tuple[object, bool]]:
    """The nodes rofi actually keeps, in parse order, with a "still in effect" flag.

    ``@theme`` resets the theme, so everything parsed before it is thrown away.
    The flag is False for those nodes: the app can then tell the user that a
    property is in the file and has no effect.
    """
    nodes = list(doc.nodes)
    reset_at = doc.last_theme_index()
    out: list[tuple[object, bool]] = []
    for index, node in enumerate(nodes):
        if isinstance(node, Section):
            for child in node.body:
                if isinstance(child, Declaration):
                    out.append((child, reset_at is None or index > reset_at))
    return out


__all__ = [
    "COLOR_ALIAS",
    "COLOR_TARGET",
    "Declaration",
    "RasiDocument",
    "Section",
    "Statement",
    "Token",
    "Trivia",
    "add_declaration",
    "effective_nodes",
    "parse",
    "set_value_in_nodes",
    "tokenize",
]
