"""Binding lines: bindsym, bindcode and bind, with or without flags.

The grammar is i3 4.24's (parser-specs/config.spec, states BINDING and
BINDCOMMAND): any number of flags, then modifiers joined with ``+`` and one
key, then the command as the rest of the line. Flags may also come after the
key, which i3 accepts and people do write, so both positions are read.

A line this cannot split into key and command is reported as not understood
rather than guessed at. The editor shows those read-only: writing a plausible
line over one the app did not understand is how a config loses a binding.
"""

from __future__ import annotations

from dataclasses import dataclass

FLAGS = ("--release", "--border", "--whole-window", "--exclude-titlebar", "--no-warn", "--locked")
MODIFIERS = (
    "Mod1", "Mod2", "Mod3", "Mod4", "Mod5",
    "Shift", "Control", "Ctrl", "Mode_switch",
    "Group1", "Group2", "Group3", "Group4", "$mod",
)
MOUSE_KEYS = ("button1", "button2", "button3", "button4", "button5", "button6", "button7")
KINDS = ("bindsym", "bindcode", "bind")

# i3 accepts the modifier words in any case: `shift` and `Shift` are the same
# modifier, which people do write. The canonical spelling is kept on the way in.
_CANONICAL = {modifier.lower(): modifier for modifier in MODIFIERS}
_CANONICAL["ctrl"] = "Control"


@dataclass(frozen=True)
class Binding:
    kind: str
    flags: tuple[str, ...]
    key: str
    command: str
    understood: bool = True

    @property
    def modifiers(self) -> tuple[str, ...]:
        if not self.understood:
            return ()
        parts = self.key.split("+")
        return tuple(parts[:-1])

    @property
    def keysym(self) -> str:
        if not self.understood:
            return ""
        return self.key.split("+")[-1]

    def line(self) -> str:
        parts = [self.kind, *self.flags, self.key, self.command]
        return " ".join(part for part in parts if part)

    def with_values(self, *, key: str, command: str, flags: tuple[str, ...]) -> "Binding":
        return Binding(self.kind, tuple(flags), key.strip(), command.strip(), True)


def parse_line(kind: str, args: str) -> Binding:
    """Split a binding's argument text into flags, key and command."""
    tokens = args.split()
    if len(tokens) < 2:
        return Binding(kind, (), "", args.strip(), understood=False)

    flags: list[str] = []
    index = 0
    while index < len(tokens) and tokens[index] in FLAGS:
        flags.append(tokens[index])
        index += 1
    if index >= len(tokens):
        return Binding(kind, tuple(flags), "", "", understood=False)

    key = tokens[index]
    index += 1
    while index < len(tokens) and tokens[index] in FLAGS:
        flags.append(tokens[index])
        index += 1

    command = " ".join(tokens[index:]).strip()
    if not command:
        return Binding(kind, tuple(flags), key, "", understood=False)

    parts = key.split("+")
    if len(parts) == 1:
        good = bool(parts[0]) and " " not in parts[0]
    else:
        canonical = []
        for part in parts[:-1]:
            if part.startswith("$"):
                canonical.append(part)
            elif part.lower() in _CANONICAL:
                canonical.append(_CANONICAL[part.lower()])
            else:
                return Binding(kind, tuple(flags), key, command, understood=False)
        good = bool(parts[-1])
        if good:
            key = "+".join([*canonical, parts[-1]])
    if not good:
        return Binding(kind, tuple(flags), key, command, understood=False)
    return Binding(kind, tuple(flags), key, command, True)


def split_key(key: str) -> tuple[tuple[str, ...], str]:
    parts = key.split("+") if key else []
    if not parts:
        return (), ""
    return tuple(parts[:-1]), parts[-1]
