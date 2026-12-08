"""A small, strict reader for the preset document.

The preset format is a corner of TOML: tables, arrays of tables, and values that
are strings, integers or booleans. That is all a preset needs, and reading only
that is a feature rather than a shortcut, because an imported preset is a file
from outside: anything this reader does not understand is refused with the line
it is on, instead of being half-read by a library that accepts more than the
engine will honour.

What it does not accept, each with its own message: nested or dotted tables,
inline tables, arrays, multi-line strings, floats, dates. A preset that needs
one of those needs the format widened first, deliberately.

It keeps line numbers, which the preset format needs: a refusal says which entry
it came from, and an entry is only useful to the person who can find it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_KEY = re.compile(r"[A-Za-z0-9_-]+")
_INT = re.compile(r"-?\d+")
_ESCAPES = {'"': '"', "\\": "\\", "n": "\n", "t": "\t"}


class TomlError(ValueError):
    """The document is not in the preset format, and this says where."""

    def __init__(self, message: str, line: int = 0) -> None:
        self.line = line
        where = f"line {line}: " if line else ""
        super().__init__(f"{where}{message}")


@dataclass(frozen=True)
class Entry:
    key: str
    value: object
    line: int


@dataclass
class Table:
    name: str
    line: int
    entries: list[Entry] = field(default_factory=list)
    array: bool = False  # declared with [[ ]]

    def get(self, key: str) -> Entry | None:
        for entry in self.entries:
            if entry.key == key:
                return entry
        return None

    def keys(self) -> list[str]:
        return [entry.key for entry in self.entries]

    def text(self, key: str) -> str | None:
        entry = self.get(key)
        return entry.value if entry is not None and isinstance(entry.value, str) else None

    def number(self, key: str) -> int | None:
        entry = self.get(key)
        return entry.value if entry is not None and isinstance(entry.value, int) else None


def _strip_comment(line: str) -> str:
    """Drop a # comment, but not a # inside a string."""
    quote = ""
    out = []
    for char in line:
        if quote:
            out.append(char)
            if char == quote:
                quote = ""
            continue
        if char in ('"', "'"):
            quote = char
            out.append(char)
            continue
        if char == "#":
            break
        out.append(char)
    return "".join(out)


def _check_name(name: str, line: int) -> None:
    if not name:
        raise TomlError("a table needs a name", line)
    if "." in name:
        raise TomlError(
            f"[{name}]: nested tables are not part of the preset format", line
        )
    if not _KEY.fullmatch(name):
        raise TomlError(
            f"[{name}]: a table name is letters, digits, - and _", line
        )


def _string(text: str, line: int) -> str:
    quote = text[0]
    body = text[1:-1]
    if quote == "'":
        return body
    out = []
    index = 0
    while index < len(body):
        char = body[index]
        if char != "\\":
            out.append(char)
            index += 1
            continue
        index += 1
        if index >= len(body):
            raise TomlError("a string ends in a backslash", line)
        escape = body[index]
        if escape not in _ESCAPES:
            raise TomlError(f"\\{escape} is not an escape the preset format uses", line)
        out.append(_ESCAPES[escape])
        index += 1
    return "".join(out)


def _value(text: str, line: int) -> object:
    if not text:
        raise TomlError("a key needs a value", line)
    if text[0] in ('"', "'"):
        if len(text) < 2 or text[-1] != text[0]:
            raise TomlError("a string has to open and close on one line", line)
        return _string(text, line)
    if text in ("true", "false"):
        return text == "true"
    if _INT.fullmatch(text):
        return int(text)
    if text.startswith("["):
        raise TomlError(
            "arrays are not part of the preset format: write one entry per value", line
        )
    if text.startswith("{"):
        raise TomlError("inline tables are not part of the preset format", line)
    if "." in text and _INT.fullmatch(text.replace(".", "", 1).replace("-", "", 1)):
        raise TomlError("decimals are not part of the preset format", line)
    raise TomlError(
        f"{text!r} is not a value the preset format uses: quote it as a string", line
    )


def parse(text: str) -> list[Table]:
    """Read the document into tables, in the order they appear."""
    tables: list[Table] = []
    current: Table | None = None
    for number, raw in enumerate(text.splitlines(), start=1):
        line = _strip_comment(raw).strip()
        if not line:
            continue
        if line.startswith("[["):
            if not line.endswith("]]"):
                raise TomlError("an array of tables opens with [[ and closes with ]]", number)
            name = line[2:-2].strip()
            _check_name(name, number)
            current = Table(name, number, array=True)
            tables.append(current)
            continue
        if line.startswith("["):
            if not line.endswith("]"):
                raise TomlError("a table opens with [ and closes with ]", number)
            name = line[1:-1].strip()
            _check_name(name, number)
            current = Table(name, number)
            tables.append(current)
            continue
        if "=" not in line:
            raise TomlError(f"expected key = value, found {line!r}", number)
        key, _, value = line.partition("=")
        key = key.strip()
        if not _KEY.fullmatch(key):
            raise TomlError(f"{key!r} is not a key name", number)
        if current is None:
            raise TomlError(f"{key} is set before any table", number)
        if current.get(key) is not None:
            raise TomlError(f"{key} is set twice in [{current.name}]", number)
        current.entries.append(Entry(key, _value(value.strip(), number), number))
    return tables
