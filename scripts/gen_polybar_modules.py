"""Generate the polybar module table from polybar's own documentation.

Run it when the documentation changes, not at install time:

    python3 scripts/gen_polybar_modules.py --wiki /path/to/polybar-wiki

The output is committed, so the app never needs the documentation at runtime,
and the diff of this file is reviewable line by line. Every page that does not
parse stops the run with the page named, because a silently empty module would
look finished.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from i3paw.schema import polybar_docs as docs  # noqa: E402
from i3paw.schema.model import BOOL as K_BOOL, COLOR as K_COLOR, FLOAT as K_FLOAT
from i3paw.schema.model import INT as K_INT, STRING as K_STRING

# The model keeps kinds as their own lowercase names; the generated file uses
# the constant names so a reader can see which one each option is.
KIND_NAMES = {K_BOOL: "BOOL", K_COLOR: "COLOR", K_FLOAT: "FLOAT", K_INT: "INT", K_STRING: "STRING"}

# module name -> (type, documentation page, one line of what it shows)
MODULES = {
    "alsa": ("internal/alsa", "Module:-alsa.md", "ALSA volume, as a bar, a ramp or a label."),
    "backlight": ("internal/backlight", "Module:-backlight.md",
                  "Screen brightness through a sysfs backlight device."),
    "battery": ("internal/battery", "Module:-battery.md",
                "Capacity, state, and the animations for charging and low power."),
    "bspwm": ("internal/bspwm", "Module:-bspwm.md",
              "bspwm desktops, with their own click and scroll behaviour."),
    "cpu": ("internal/cpu", "Module:-cpu.md", "CPU load, total and per core."),
    "date": ("internal/date", "Module:-date.md",
             "The date, the time, or both. There is no separate clock module: a clock is "
             "[module/date] with a time label."),
    "filesystem": ("internal/fs", "Module:-filesystem.md",
                   "Mounted filesystems, used and free space."),
    "github": ("internal/github", "Module:-github.md",
               "Unread notifications and pull requests from the GitHub API."),
    "i3": ("internal/i3", "Module:-i3.md",
           "i3 workspaces, with their own click and scroll behaviour."),
    "memory": ("internal/memory", "Module:-memory.md",
               "RAM and swap, as a bar, a ramp or a label."),
    "mpd": ("internal/mpd", "Module:-mpd.md", "Music Player Daemon state and the current song."),
    "network": ("internal/network", "Module:-network.md",
                "Link state, signal and transfer speeds."),
    "pulseaudio": ("internal/pulseaudio", "Module:-pulseaudio.md",
                   "Volume, mute state and the sink."),
    "temperature": ("internal/temperature", "Module:-temperature.md",
                    "A temperature sensor from hwmon or a thermal zone."),
    "xbacklight": ("internal/xbacklight", "Module:-xbacklight.md",
                   "Brightness through xbacklight rather than a sysfs device."),
    "xkeyboard": ("internal/xkeyboard", "Module:-xkeyboard.md", "The current keyboard layout."),
    "xwindow": ("internal/xwindow", "Module:-xwindow.md", "The title of the focused window."),
    "xworkspaces": ("internal/xworkspaces", "Module:-xworkspaces.md",
                    "EWMH workspaces, for a window manager that is not i3."),
    "script": ("custom/script", "Module:-script.md",
               "A command's output, refreshed on an interval or read line by line."),
    "text": ("custom/text", "Module:-text.md",
             "A fixed string, with click and scroll actions of its own."),
    "menu": ("custom/menu", "Module:-menu.md",
             "A text menu. Its items are menu-LEVEL-N keys, so the levels are whatever "
             "the section writes."),
    "ipc": ("custom/ipc", "Module:-ipc.md",
            "Commands run by polybar-msg; each hook's output is the module's content."),
}

# The pages whose example section is not named after the module.
SECTIONS = {
    "xbacklight": "backlight",
    "xwindow": "title",
    "xworkspaces": "ewmh",
    # The custom module pages name their example after the thing being shown,
    # not after the module: script shows [module/pkgupdates-available] and so on.
    "script": "pkgupdates-available",
    "text": "my-text-label",
    "menu": "menu-apps",
    "ipc": "subscriber",
}

# Keys a module reads in families rather than one at a time: env-NAME, hook-N,
# menu-LEVEL-N. The documentation can only show examples of these, so the table
# declares the family and the page shows the keys the section actually writes.
# pattern -> (kind, how it is written, what it holds)
FAMILIES = {
    "script": (
        ("env-*", "STRING", "env-NAME",
         "An environment variable for the script: NAME is the variable's name."),
    ),
    "ipc": (
        ("hook-*", "STRING", "hook-N",
         "A shell command. polybar-msg action <module> hook N runs hook-N."),
        ("format-*", "STRING", "format-N",
         "The format for hook N, and the colours that go with it."),
    ),
    "menu": (
        ("menu-*-*-exec", "STRING", "menu-LEVEL-N-exec", "The command a menu item runs."),
        ("menu-*-*", "STRING", "menu-LEVEL-N",
         "A menu item's text, or the colours of one: menu-LEVEL-N-foreground."),
    ),
}

# The two modules with no page of their own. Read from the source instead:
# counter takes only a format, and tray's real settings are the bar's tray-*
# keys, which the bar page already owns.
FROM_SOURCE = {
    "counter": (
        "internal/counter",
        "A countdown or count-up number. It takes a format and nothing else; "
        "the interval is the bar's own.",
        [("format", "<label>", "STRING")],
    ),
    "tray": (
        "internal/tray",
        "The system tray. Its position, size, colours and spacing are the bar's "
        "tray-* keys, which the bar page owns; the module itself only says where "
        "the tray sits in the format.",
        [("format", "<tray>", "STRING")],
    ),
}

# Keys the page documents only inside a comment, so the parser never sees them.
# Both are real: polybar reads them today. The third item is whether the page
# marks the key deprecated.
EXTRA = {
    "text": [
        ("content", "STRING", "content (deprecated)",
         "Deprecated in 3.7 in favour of label. polybar still reads it.", True),
    ],
    "menu": [
        ("format", "STRING", "Format",
         "The page shows this line commented out, because <label-toggle><menu> is the "
         "default.", False),
    ],
}

# Where a name or a documented example would give the wrong type.
NOTES = {
    "ramp-coreload-spacing": "An extent: a number in points, or a number with px or pt.",
    "udspeed-minwidth": "Minimum width of the speed number, in characters.",
    "speed-unit": "B/s, kB/s, KB/s, MB/s or GB/s; polybar hands it to the speed formatter.",
    "interface-type": "Used only when interface is empty: wired or wireless picks the first device.",
    "date": "strftime, not a polybar format string.",
    "time": "strftime, not a polybar format string.",
    "date-alt": "strftime, shown while the toggled state is on.",
    "time-alt": "strftime, shown while the toggled state is on.",
    "time-format": "strftime, used for the time left while charging or discharging.",
    "ws-icon-N": "name;label, one per workspace.",
    "icon-N": "name;label, one per workspace.",
    "format": "A polybar format string: <tag> names, %{...} formatting and text.",
    "full-at": "Percentage at which the battery counts as full.",
    "low-at": "Percentage at which the battery counts as low.",
    "battery": "The sysfs battery name, BAT0 by default.",
    "adapter": "The sysfs adapter name, ADP1 by default.",
    "card": "The backlight device under /sys/class/backlight.",
    "hwmon-path": "A hwmon device path; used instead of the thermal zone when set.",
    "exec": "A shell command; its output is the module's content.",
    "tail": "Keep the command running and read its output line by line.",
}

STRFTIME = {
    "date": ("date", "date-alt", "time", "time-alt"),
    "battery": ("time-format",),
}

HEADER = '''"""polybar's modules: the options each internal module reads.

Generated by scripts/gen_polybar_modules.py from the module documentation that
ships with polybar 3.7, then reviewed. The option lists and the example values
are the documentation's; the types are what polybar's parser does with the key,
which is not always what the name suggests:

* interval, poll-interval and scroll-interval are durations with a fractional
  part, so 0.5 is a legal interval.
* ramp-coreload-spacing is an extent: a number in points, or a number with px
  or pt after it. A pixel count and an extent are different parses.
* date, time, date-alt, time-alt and time-format are strftime strings, so %H is
  an hour and not a tag. They are excluded from the format keys below.
* an action command starts with #, which is also how a colour starts, so the
  key decides: scroll-up = #bspwm.prev is a command, background = #1e1e2e is a
  colour.
* ws-icon-N and icon-N are name;label pairs, one per workspace.

A module's own type is not editable: [module/cpu] with type = internal/memory is
a different module, so the page creates and removes whole sections.
"""

from __future__ import annotations

from dataclasses import dataclass

from .model import BOOL, COLOR, ENUM, FLOAT, INT, STRING, Setting


@dataclass(frozen=True)
class Module:
    name: str  # the part after module/
    type: str  # the value of type =
    blurb: str
    settings: tuple[Setting, ...]
    families: tuple[Setting, ...] = ()  # keys read in families: env-*, menu-LEVEL-N

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(setting.name for setting in self.settings)


def _s(name: str, label: str, kind: str, **kw) -> Setting:
    return Setting(name, label, "Options", kind, block=("module",), doc=name, **kw)

'''


def _matches(pattern: str, key: str) -> bool:
    """Whether a family pattern like menu-*-* covers a key like menu-1-3."""
    import re

    return re.fullmatch(re.escape(pattern).replace(r"\*", ".+"), key) is not None


def emit() -> str:
    out = [HEADER]
    for module, (type_value, page, blurb) in MODULES.items():
        patterns = [spec[0] for spec in FAMILIES.get(module, ())]
        out.append(f"\n{module.upper()} = Module(\n    {module!r},\n    {type_value!r},\n    {blurb!r},\n    (\n")
        out.append("        # generated from " + page + "\n")
        for option in OPTIONS[module]:
            if any(_matches(pattern, option.name) for pattern in patterns):
                continue
            extra = ""
            if option.name in NOTES:
                extra = f", note={NOTES[option.name]!r}"
            if option.name == "interface-type":
                extra = ", values=('wired', 'wireless')"
            out.append(
                f"        _s({option.name!r}, {option.label!r}, {KIND_NAMES[option.kind]}{extra}),\n"
            )
        for name, kind, label, note, deprecated in EXTRA.get(module, ()):
            flag = ", deprecated=True" if deprecated else ""
            out.append(f"        _s({name!r}, {label!r}, {kind}, note={note!r}{flag}),\n")
        out.append("    ),\n")
        specs = FAMILIES.get(module, ())
        if specs:
            out.append("    families=(\n")
            out.append("        # a family of keys, not one key\n")
            for pattern, kind, label, note in specs:
                out.append(f"        _s({pattern!r}, {label!r}, {kind}, note={note!r}),\n")
            out.append("    ),\n")
        out.append(")\n")
    for module, (type_value, blurb, entries) in FROM_SOURCE.items():
        out.append(f"\n{module.upper()} = Module(\n    {module!r},\n    {type_value!r},\n    {blurb!r},\n    (\n")
        out.append("        # read from src/modules/" + module + ".cpp: no page documents it\n")
        for name, example, kind in entries:
            out.append(f"        _s({name!r}, {name.capitalize()!r}, {kind}, note={NOTES[name]!r}),\n")
        out.append("    ),\n)\n")

    # A label key is a format string only if it can hold something that expands.
    # menu's label-open = Apps and text's label = Some random label are plain
    # text: a palette of tags over them would offer insertions that mean nothing
    # there, and the page says so by showing no tokens for them.
    plain = {}
    for module, options in OPTIONS.items():
        bare = [
            option.name
            for option in options
            if option.name.startswith("label")
            and not option.name.endswith(("-foreground", "-background", "-underline", "-padding", "-width"))
            and not any(mark in (option.example or "") for mark in ("%", "<", "{"))
        ]
        if bare:
            plain[module] = tuple(bare)

    names = list(MODULES) + list(FROM_SOURCE)
    out.append("\n# The label keys that hold plain text rather than a format string: a menu\n")
    out.append("# item's text, a text module's label. They get a plain row, because a\n")
    out.append("# palette of tags over them would offer insertions that do nothing.\n")
    out.append("PLAIN_LABELS: dict[str, tuple[str, ...]] = {\n")
    for module, keys in plain.items():
        joined = ", ".join(repr(key) for key in keys) + ("," if len(keys) == 1 else "")
        out.append(f"    {module!r}: ({joined}),\n")
    out.append("}\n")
    out.append("\n# The keys whose value is a strftime string rather than a polybar format\n")
    out.append("# string. A format editor that treats %H as a tag turns the clock into the\n")
    out.append("# literal text \"%H\", which is the quiet kind of damage this list stops.\n")
    out.append("STRFTIME_KEYS = {\n")
    for module, keys in STRFTIME.items():
        joined = ", ".join(repr(key) for key in keys) + ("," if len(keys) == 1 else "")
        out.append(f"    {module!r}: ({joined}),\n")
    out.append("}\n")
    out.append('''
# The keys that hold a polybar format string: format and label and their
# variants. ramp-N and icon-N are single glyphs, and bar-* are settings, so
# they are not format strings even though a format string draws them.
FORMAT_PREFIXES = ("format", "label")


def is_strftime(module: "Module", key: str) -> bool:
    return key in STRFTIME_KEYS.get(module.name, frozenset())


def is_format_key(module: "Module", key: str) -> bool:
    """Whether polybar reads this key as a format string with tags in it."""
    if is_strftime(module, key):
        return False
    if key in PLAIN_LABELS.get(module.name, ()):
        return False
    if key.endswith(("-foreground", "-background", "-underline", "-padding", "-width")):
        return False
    return key.startswith(FORMAT_PREFIXES)


def format_keys(module: "Module") -> tuple[str, ...]:
    return tuple(setting.name for setting in module.settings if is_format_key(module, setting.name))


def format_tags(text: str) -> tuple[str, ...]:
    """The <tag> names in a format string, in order, without duplicates."""
    import re

    found: list[str] = []
    for name in re.findall(r"<([a-z0-9-]+)>", text or ""):
        if name not in found:
            found.append(name)
    return tuple(found)


def unknown_tags(module: "Module", text: str, documented: tuple[str, ...] = ()) -> tuple[str, ...]:
    """Tags in the text the module does not document.

    polybar prints a tag it does not know as literal text, so these are marked
    rather than refused.
    """
    known = set(documented)
    return tuple(tag for tag in format_tags(text) if tag not in known)

''')
    out.append("\n# The tags each module's format string may use, from the tag lists in the\n")
    out.append("# documentation. A tag outside the list is marked, never refused.\n")
    out.append("DOCUMENTED_TAGS: dict[str, tuple[str, ...]] = {\n")
    for module in names:
        found = TAGS.get(module, ())
        joined = ", ".join(repr(tag) for tag in found) + ("," if len(found) == 1 else "")
        out.append(f"    {module!r}: ({joined}),\n")
    out.append("}\n")
    out.append('''

def documented_tags(module: Module) -> tuple[str, ...]:
    """The tags the module documents for its format strings."""
    return DOCUMENTED_TAGS.get(module.name, ())


''')
    out.append("MODULES: tuple[Module, ...] = (\n")
    for module in names:
        out.append(f"    {module.upper()},\n")
    out.append(")\nBY_NAME = {module.name: module for module in MODULES}\n")
    out.append("BY_TYPE = {module.type: module for module in MODULES}\n")
    out.append('''

def module_for(type_value: str) -> Module | None:
    """The module a type = value names, e.g. internal/cpu."""
    return BY_TYPE.get(type_value.strip())


def names() -> tuple[str, ...]:
    return tuple(module.name for module in MODULES)


def _matches(pattern: str, key: str) -> bool:
    """Whether a family pattern like menu-*-* covers a key like menu-1-3."""
    import re

    return re.fullmatch(re.escape(pattern).replace(r"\*", ".+"), key) is not None


def setting_for(module: Module, key: str) -> Setting | None:
    """The setting a key belongs to: its own, or the family that covers it.

    A family answers with the family's setting carrying the real key, so the row
    it builds edits menu-1-3 rather than the pattern.
    """
    from dataclasses import replace

    for setting in module.settings:
        if setting.name == key:
            return setting
    for family in module.families:
        if _matches(family.name, key):
            return replace(family, name=key, label=key)
    return None


def option(module: Module, key: str) -> Setting | None:
    return setting_for(module, key)


def matches(pattern: str, key: str) -> bool:
    """Whether a key belongs to a family, e.g. menu-1-3 to menu-*-*."""
    return _matches(pattern, key)


def family_keys(module: Module, keys) -> list[tuple[Setting, list[str]]]:
    """Each family with the keys of this section that belong to it, in file order.

    A key lands in the first family that covers it and no other. menu-*-* also
    matches menu-0-0-exec, so without this the exec keys would be drawn twice,
    and the second row would be the one edits were read from.
    """
    out = [(family, []) for family in module.families]
    for key in keys:
        for family, bucket in out:
            if _matches(family.name, key):
                bucket.append(key)
                break
    return out
''')
    return "".join(out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wiki", required=True, help="the polybar wiki checkout")
    parser.add_argument("--out", default="src/i3paw/schema/modules.py")
    args = parser.parse_args()
    wiki = Path(args.wiki)

    global OPTIONS, TAGS
    OPTIONS = {}
    TAGS = {}
    for module, (_type, page, _blurb) in MODULES.items():
        path = wiki / page
        if not path.is_file():
            print(f"missing page: {page}", file=sys.stderr)
            return 2
        text = path.read_text(encoding="utf-8")
        OPTIONS[module] = docs.options(text, module, page, SECTIONS.get(module))
        TAGS[module] = docs.tags(text)
    for module in FROM_SOURCE:
        TAGS.setdefault(module, ())
    Path(args.out).write_text(emit(), encoding="utf-8")
    print(f"wrote {args.out}: {len(OPTIONS) + len(FROM_SOURCE)} modules")
    return 0


OPTIONS = {}
TAGS = {}

if __name__ == "__main__":
    raise SystemExit(main())
