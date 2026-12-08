"""The preset document: what a preset may say, and the refusal when it cannot.

A preset is data, and an imported preset is data from outside. Both go through
this one reader, so a file someone sends cannot say anything a shipped look
cannot say. Every refusal names the line and the entry, because the person
reading it has the file open.

The document is:

    [preset]
    id = "catppuccin-mocha"
    name = "Catppuccin Mocha"
    version = 1
    description = "Dark, rounded, blurred, soft shadows."

    [[set]]
    tool = "polybar"
    section = "bar/main"
    key = "background"
    value = "#1e1e2e"

    [[font]]
    target = "polybar.bar"
    size = 10

    [[asset]]
    kind = "icon-theme"
    name = "Papirus-Dark"
    on_missing = "skip"

    [[wallpaper]]
    kind = "generated"

A value is always a string: it is the exact text the file should have, so the
diff can show it and the write can be byte for byte. A number written bare is
refused with the line it is on, because accepting it would mean guessing how to
spell it back.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .adapter import Change, PresetError
from .toml import Table, TomlError
from .toml import parse as parse_tables

# The tools a [[set]] may name. A tool is not a component: xresources serves the
# terminal, the fonts and the cursors at once, and the coverage table groups by
# component. See presets/components.py.
TOOLS: tuple[str, ...] = (
    "i3",
    "picom",
    "polybar",
    "dunst",
    "rofi",
    "gtk",
    "xresources",
    "terminal",
    "wallpaper",
    "icons",
    "cursors",
)

# Where a font slot can point. Each is a place one tool spells a font its own
# way; the adapter for that tool turns the slot into its own syntax.
FONT_TARGETS: tuple[str, ...] = (
    "i3.title",
    "i3.bar",
    "polybar.bar",
    "rofi.window",
    "dunst.global",
    "gtk.ui",
    "gtk.mono",
    "terminal",
)

ASSET_KINDS: tuple[str, ...] = ("font", "icon-theme", "cursor-theme")
ON_MISSING: tuple[str, ...] = ("skip", "fail")
WALLPAPER_KINDS: tuple[str, ...] = ("generated", "file")
WALLPAPER_MODES: tuple[str, ...] = ("fill", "fit", "center", "tile", "stretch")

PRESET_KEYS: tuple[str, ...] = ("id", "name", "version", "description", "preview")
SET_KEYS: tuple[str, ...] = ("tool", "key", "value", "section", "file")
FONT_KEYS: tuple[str, ...] = ("target", "size", "weight", "family")
ASSET_KEYS: tuple[str, ...] = ("kind", "name", "on_missing")
WALLPAPER_KEYS: tuple[str, ...] = ("kind", "mode", "path")

_SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
_ENTRIES = ("set", "font", "asset", "wallpaper")


class DocumentError(PresetError):
    """The document cannot be a preset, and the message says which line."""


@dataclass(frozen=True)
class Font:
    """A font slot: the size and weight land, the family only if it is installed."""

    target: str
    size: int | None = None
    weight: str | None = None
    family: str | None = None
    line: int = 0

    @property
    def slot(self) -> str:
        return f"font:{self.target}"

    def describe(self) -> str:
        bits = [self.target]
        if self.size is not None:
            bits.append(f"size {self.size}")
        if self.weight:
            bits.append(self.weight)
        if self.family:
            bits.append(self.family)
        return " ".join(bits)


@dataclass(frozen=True)
class Asset:
    """Something that has to exist on this machine, checked before it is used."""

    kind: str
    name: str
    on_missing: str = "skip"
    line: int = 0

    def describe(self) -> str:
        return f"{self.kind} {self.name}"


@dataclass(frozen=True)
class Wallpaper:
    """A wallpaper the preset asks for: a generated one, or a file it names."""

    kind: str
    mode: str = "fill"
    path: str | None = None
    line: int = 0


@dataclass
class Preset:
    id: str
    name: str
    version: int = 1
    description: str = ""
    preview: str = ""
    sets: list[Change] = field(default_factory=list)
    fonts: list[Font] = field(default_factory=list)
    assets: list[Asset] = field(default_factory=list)
    wallpapers: list[Wallpaper] = field(default_factory=list)
    source: Path | None = None
    shipped: bool = False

    @property
    def empty(self) -> bool:
        return not (self.sets or self.fonts or self.assets or self.wallpapers)

    @property
    def tools(self) -> list[str]:
        """The tools this preset reaches, in the order they first appear."""
        out: list[str] = []
        for change in self.sets:
            if change.tool not in out:
                out.append(change.tool)
        if self.fonts:
            for target in self.fonts:
                tool = target.target.split(".")[0]
                if tool not in out:
                    out.append(tool)
        if self.wallpapers and "wallpaper" not in out:
            out.append("wallpaper")
        if self.assets:
            for asset in self.assets:
                tool = {"icon-theme": "icons", "cursor-theme": "cursors"}.get(asset.kind, "fonts")
                if tool not in out:
                    out.append(tool)
        return out

    def summary(self) -> str:
        """One sentence: what this preset reaches and how much of it."""
        counts = []
        if self.sets:
            counts.append(f"{len(self.sets)} key{'s' if len(self.sets) != 1 else ''}")
        if self.fonts:
            counts.append(f"{len(self.fonts)} font slot{'s' if len(self.fonts) != 1 else ''}")
        if self.assets:
            counts.append(f"{len(self.assets)} asset{'s' if len(self.assets) != 1 else ''}")
        if self.wallpapers:
            counts.append(f"{len(self.wallpapers)} wallpaper")
        what = ", ".join(counts) or "nothing"
        return f"{what} in {', '.join(self.tools) or 'no tool'}"


def _fail(table: Table, message: str) -> DocumentError:
    return DocumentError(f"line {table.line}: {message}")


def _only_keys(table: Table, allowed: tuple[str, ...]) -> None:
    for key in table.keys():
        if key not in allowed:
            raise _fail(
                table,
                f"{key} is not a key a [{table.name}] entry takes: "
                f"{', '.join(allowed)}",
            )


def _text(table: Table, key: str, *, required: bool = False) -> str | None:
    entry = table.get(key)
    if entry is None:
        if required:
            raise _fail(table, f"a [{table.name}] entry needs {key}")
        return None
    if not isinstance(entry.value, str):
        raise _fail(table, f"{key} has to be a string, quoted")
    return entry.value


def _change(table: Table) -> Change:
    _only_keys(table, SET_KEYS)
    tool = _text(table, "tool", required=True)
    key = _text(table, "key", required=True)
    value = table.get("value")
    if value is None:
        raise _fail(table, "a [set] entry needs value")
    if not isinstance(value.value, str):
        raise _fail(
            table,
            "value has to be a string: quote it, so the diff and the write show the "
            "exact text the file should have",
        )
    if tool not in TOOLS:
        raise _fail(
            table,
            f"{tool} is not a tool this app manages: {', '.join(TOOLS)}",
        )
    return Change(
        tool=tool,
        key=key,
        value=value.value,
        section=_text(table, "section"),
        file=_text(table, "file"),
        line=table.line,
    )


def _font(table: Table) -> Font:
    _only_keys(table, FONT_KEYS)
    target = _text(table, "target", required=True)
    if target not in FONT_TARGETS:
        raise _fail(
            table,
            f"{target} is not a font slot: {', '.join(FONT_TARGETS)}",
        )
    size = table.number("size")
    if table.get("size") is not None and size is None:
        raise _fail(table, "size has to be a whole number")
    weight = _text(table, "weight")
    family = _text(table, "family")
    if size is None and weight is None and family is None:
        raise _fail(table, f"a font slot needs a size, a weight or a family ({target})")
    return Font(target=target, size=size, weight=weight, family=family, line=table.line)


def _asset(table: Table) -> Asset:
    _only_keys(table, ASSET_KEYS)
    kind = _text(table, "kind", required=True)
    name = _text(table, "name", required=True)
    on_missing = _text(table, "on_missing") or "skip"
    if kind not in ASSET_KINDS:
        raise _fail(table, f"{kind} is not an asset kind: {', '.join(ASSET_KINDS)}")
    if on_missing not in ON_MISSING:
        raise _fail(
            table,
            f'on_missing = "{on_missing}" is not a choice: {", ".join(ON_MISSING)}. '
            "The app never installs anything",
        )
    return Asset(kind=kind, name=name, on_missing=on_missing, line=table.line)


def _wallpaper(table: Table) -> Wallpaper:
    _only_keys(table, WALLPAPER_KEYS)
    kind = _text(table, "kind", required=True)
    mode = _text(table, "mode") or "fill"
    path = _text(table, "path")
    if kind not in WALLPAPER_KINDS:
        raise _fail(table, f"{kind} is not a wallpaper kind: {', '.join(WALLPAPER_KINDS)}")
    if mode not in WALLPAPER_MODES:
        raise _fail(table, f"{mode} is not a wallpaper mode: {', '.join(WALLPAPER_MODES)}")
    if kind == "file" and not path:
        raise _fail(table, "a wallpaper of kind file needs a path")
    if kind == "generated" and path:
        raise _fail(table, "a generated wallpaper has no path: it is drawn, not read")
    return Wallpaper(kind=kind, mode=mode, path=path, line=table.line)


def parse(text: str, *, source: Path | None = None, shipped: bool = False) -> Preset:
    """Read a preset document, or refuse it with the line that is wrong."""
    try:
        tables = parse_tables(text)
    except TomlError as error:
        raise DocumentError(str(error)) from error

    headers = [table for table in tables if table.name == "preset"]
    if not headers:
        raise DocumentError("a preset needs a [preset] table with an id and a name")
    if len(headers) > 1:
        raise DocumentError(
            f"line {headers[1].line}: a preset has one [preset] table, this file has {len(headers)}"
        )
    header = headers[0]
    if header.array:
        raise DocumentError(f"line {header.line}: [preset] is a table, not an array of tables")
    _only_keys(header, PRESET_KEYS)

    name = _text(header, "name", required=True)
    identifier = _text(header, "id", required=True)
    if not _SLUG.fullmatch(identifier):
        raise _fail(header, f"{identifier} is not an id: lower case letters, digits and -")
    version = header.number("version")
    if header.get("version") is not None and version is None:
        raise _fail(header, "version has to be a whole number")
    if version is not None and version < 1:
        raise _fail(header, "version starts at 1")

    preset = Preset(
        id=identifier,
        name=name,
        version=version or 1,
        description=_text(header, "description") or "",
        preview=_text(header, "preview") or "",
        source=source,
        shipped=shipped,
    )

    for table in tables:
        if table is header:
            continue
        if table.name not in _ENTRIES:
            raise _fail(
                table,
                f"[[{table.name}]] is not an entry a preset can have: "
                f"{', '.join('[[' + name + ']]' for name in _ENTRIES)}",
            )
        if not table.array:
            raise _fail(table, f"[{table.name}] is an array of entries: write [[{table.name}]]")
        if table.name == "set":
            preset.sets.append(_change(table))
        elif table.name == "font":
            preset.fonts.append(_font(table))
        elif table.name == "asset":
            preset.assets.append(_asset(table))
        else:
            preset.wallpapers.append(_wallpaper(table))

    if preset.empty:
        raise DocumentError(f"{name} names nothing to set")

    seen: dict[tuple, Change] = {}
    for change in preset.sets:
        address = (change.tool, change.file, change.section, change.key)
        if address in seen:
            raise DocumentError(
                f"line {change.line}: {change.where()} is set twice "
                f"(first on line {seen[address].line})"
            )
        seen[address] = change
    return preset


def load(path: str | Path, *, shipped: bool = False) -> Preset:
    """Read a preset from a file, with the file named in any refusal."""
    target = Path(path)
    try:
        text = target.read_text(encoding="utf-8")
    except OSError as error:
        raise DocumentError(f"{target}: {error}") from error
    return parse(text, source=target, shipped=shipped)
