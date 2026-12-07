"""dunst config: INI with GLib key-file comment rules, plus rule sections.

Every section that is not one of the five built-in ones is a rule: dunst treats
an unknown section name as a rule definition. Keeping that distinction here
means the UI can list rules without guessing.
"""

from __future__ import annotations

from .ini import IniDocument, parse_ini

BUILTIN_SECTIONS = ("global", "experimental", "urgency_low", "urgency_normal", "urgency_critical")


def parse(text: str) -> IniDocument:
    return parse_ini(text, "dunst", inline_comments=False)


def rules(doc: IniDocument) -> list[str]:
    """Section names that dunst will read as rules, in file order."""
    seen: list[str] = []
    for name in doc.sections():
        if name in BUILTIN_SECTIONS:
            continue
        if name not in seen:
            seen.append(name)
    return seen


def drop_in_dir(config_path: str) -> str:
    """dunst reads ``<dunstrc>.d/*`` drop-ins after the base file."""
    return config_path + ".d"
