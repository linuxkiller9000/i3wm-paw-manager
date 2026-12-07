"""Reading polybar's module documentation into option tables.

This is the part that decides what a module's options are and what type each
one has, so it is a module with tests rather than a script that happens to run.
Two things it refuses to guess:

* A page can show more than one section. The filesystem page shows a [bar/...]
  block to explain how its modules are placed, so keys that appear only inside
  a bar block are not options of the module. Only the module's own section is
  read.
* polybar action commands start with #. ``scroll-up = #bspwm.prev`` is a command
  to run, not a colour, so a leading # is only a colour when the key is a
  colour key.

When a page does not yield the module's own section, that is an error naming
the page: a silently empty table would look finished.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .model import BOOL, COLOR, FLOAT, INT, STRING

# Keys whose value is a polybar action: a command to run, not a value to show.
ACTION_PREFIXES = ("click-", "scroll-", "double-click-", "exec")
# Keys polybar parses as a duration with a fractional part.
DURATION_KEYS = ("interval", "poll-interval", "scroll-interval")
COLOUR_SUFFIXES = ("-foreground", "-background")
COLOUR_KEYS = ("foreground", "background", "underline", "overline")

OPTION_RE = re.compile(r"^([a-z0-9-]+) ?= ?(.*)$")
SECTION_RE = re.compile(r"^\[([^\]]+)\]$")
FENCE_RE = re.compile(r"^```")


class DocError(ValueError):
    """A page that could not be read, named so the page can be fixed."""

    def __init__(self, page: str, reason: str) -> None:
        super().__init__(f"{page}: {reason}")
        self.page = page
        self.reason = reason


@dataclass(frozen=True)
class Option:
    name: str
    example: str
    kind: str

    @property
    def label(self) -> str:
        return self.name.replace("-", " ").capitalize()


def _blocks(text: str) -> list[list[str]]:
    """The fenced code blocks of a markdown page, one list of lines each."""
    blocks: list[list[str]] = []
    current: list[str] | None = None
    for line in text.splitlines():
        if FENCE_RE.match(line.strip()):
            if current is None:
                current = []
            else:
                blocks.append(current)
                current = None
            continue
        if current is not None:
            current.append(line)
    return blocks


def section_lines(text: str, section: str) -> list[str]:
    """The lines of one [section] across every code block on the page.

    A key is taken from the section it is written in, so a [bar/...] example
    on a module's page contributes nothing to that module.
    """
    found: list[str] = []
    current: str | None = None
    for block in _blocks(text):
        for line in block:
            match = SECTION_RE.match(line.strip())
            if match:
                current = match.group(1).strip()
                continue
            # A block with no header of its own continues the section the page
            # was last talking about; the xwindow page writes [module/title] in
            # one block and its formatting options in the next.
            if current == section:
                found.append(line)
    return found


def is_action(name: str, value: str) -> bool:
    """Whether this key's value is a command polybar runs.

    A leading # means a command here, which is the same character a colour
    starts with, so the name decides: click-left = #cmd is an action, and
    background = #1e1e2e is a colour.
    """
    if name.startswith(ACTION_PREFIXES):
        return True
    if name in COLOUR_KEYS or name.endswith(COLOUR_SUFFIXES):
        return False
    return value.strip().startswith("#")


def kind_of(name: str, example: str) -> str:
    value = example.split(";")[0].strip()
    if is_action(name, value):
        return STRING
    if name in DURATION_KEYS:
        return FLOAT
    if value.lower() in ("true", "false"):
        return BOOL
    if name in COLOUR_KEYS or name.endswith(COLOUR_SUFFIXES):
        return COLOR
    if value.startswith("#"):
        return COLOR
    if re.fullmatch(r"-?\d+", value):
        return INT
    if re.fullmatch(r"-?\d+\.\d+", value):
        return FLOAT
    return STRING


def options(
    text: str, module: str, page: str | None = None, section: str | None = None
) -> tuple[Option, ...]:
    """The options the module's own section documents, in the order written.

    ``section`` is for the pages that name their example section something
    other than the module: the xbacklight page writes [module/backlight] and
    the xwindow page writes [module/title]. Guessing that would be a silent
    mismatch, so it is passed in and the page is named when it is missing.
    """
    page = page or module
    section = section or module
    lines = section_lines(text, f"module/{section}")
    if not lines:
        raise DocError(page, f"no [module/{section}] block on the page")
    found: dict[str, Option] = {}
    order: list[str] = []
    for line in lines:
        match = OPTION_RE.match(line.strip())
        if not match:
            continue
        name, example = match.group(1), match.group(2).strip()
        if name == "type":
            continue
        if name not in found:
            order.append(name)
            found[name] = Option(name, example, kind_of(name, example))
    if not order:
        raise DocError(page, f"[module/{module}] on the page sets no options")
    return tuple(found[name] for name in order)


def tags(text: str) -> tuple[str, ...]:
    """The <tag> names a page mentions in its comments, in order."""
    out: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith((";", "#")):
            continue
        for name in re.findall(r"<([a-z0-9-]+)>", line):
            if name not in out:
                out.append(name)
    return tuple(out)


def options_from_pages(pages: dict[str, str], modules: dict[str, str]) -> dict[str, tuple[Option, ...]]:
    """Every module's options, with the page named in any error.

    ``pages`` maps a page name to its text; ``modules`` maps a module name to
    the page that documents it.
    """
    out: dict[str, tuple[Option, ...]] = {}
    for module, page in modules.items():
        if page not in pages:
            raise DocError(page, f"the page for module {module} is missing")
        out[module] = options(pages[page], module, page)
    return out
