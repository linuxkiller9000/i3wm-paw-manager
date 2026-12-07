"""polybar config: INI with inline comments, includes and bar inheritance."""

from __future__ import annotations

from .ini import IniDocument, parse_ini


def parse(text: str) -> IniDocument:
    return parse_ini(text, "polybar", inline_comments=True)


def bars(doc: IniDocument) -> list[str]:
    """Names of ``[bar/<name>]`` sections, in file order."""
    out: list[str] = []
    for name in doc.sections():
        if name.startswith("bar/") and name not in out:
            out.append(name)
    return out


def modules(doc: IniDocument) -> list[str]:
    """Names of ``[module/<name>]`` sections, in file order."""
    out: list[str] = []
    for name in doc.sections():
        if name.startswith("module/") and name not in out:
            out.append(name)
    return out


def inherit_chain(doc: IniDocument, bar: str, _seen: set[str] | None = None) -> list[str]:
    """Sections a bar inherits from, most specific first.

    ``inherit = bar/main`` inside ``[bar/x]`` means x starts from main's values.
    """
    seen = _seen if _seen is not None else set()
    if bar in seen:
        return [bar]
    seen.add(bar)
    chain = [bar]
    for entry in doc.find("inherit", section=bar):
        parent = entry.value.strip()
        if parent:
            chain.extend(inherit_chain(doc, parent, seen))
    return chain


def resolved_value(doc: IniDocument, bar: str, key: str) -> str | None:
    """Value of ``key`` for a bar, following the inherit chain."""
    for section in inherit_chain(doc, bar):
        value = doc.get(key, section=section)
        if value is not None:
            return value
    return None
