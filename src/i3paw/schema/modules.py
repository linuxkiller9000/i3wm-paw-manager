"""polybar's modules: the options each internal module reads.

The option lists come from the module documentation that ships with polybar
3.7 (doc/polybar.5 and the wiki's Module:-*.md), and every type is the one
polybar's own parser uses for that key, not the one the name suggests:

* interval, poll-interval and scroll-interval are parsed as a duration with a
  fractional part, so 0.5 is a legal interval.
* *-foreground and *-background are colours, parsed by the same colour reader
  the bar uses.
* *-padding and *-width are whole pixels; animation framerate is a whole number
  of frames per second.
* ramp-coreload-spacing is an extent: a number in points, or a number with px
  or pt after it, which is a different thing from a pixel count.
* date, time, date-alt, time-alt and time-format are strftime strings, not
  polybar format strings, so %H is an hour and not a tag.
* format and label are polybar strings with tokens and tags; they are kept
  verbatim.
* ws-icon-N and icon-N are name;label pairs, one per workspace.

Nothing here is guessed from a name: where a name could be read two ways, the
entry carries a note saying how polybar reads it.

A module's own type is not editable. [module/cpu] with type = internal/memory
is a different module, so the page creates and removes whole sections instead
of retyping that one key.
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

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(setting.name for setting in self.settings)


def _s(name: str, label: str, kind: str, **kw) -> Setting:
    return Setting(name, label, "Options", kind, block=("module",), doc=name, **kw)

CPU = Module(
    'cpu',
    'internal/cpu',
    'CPU load, total and per core.',
    (
        _s('interval', 'Interval', FLOAT),
        _s('warn-percentage', 'Warn percentage', INT),
        _s('format', 'Format', STRING, note='A polybar format string: <tag> names, %{...} formatting and text.'),
        _s('label', 'Label', STRING),
        _s('label-warn', 'Label warn', STRING),
        _s('ramp-coreload-spacing', 'Ramp coreload spacing', INT, note='An extent: a number in points, or a number with px or pt.'),
        _s('ramp-coreload-0', 'Ramp coreload 0', STRING),
        _s('ramp-coreload-1', 'Ramp coreload 1', STRING),
        _s('ramp-coreload-2', 'Ramp coreload 2', STRING),
        _s('ramp-coreload-3', 'Ramp coreload 3', STRING),
        _s('ramp-coreload-4', 'Ramp coreload 4', STRING),
        _s('ramp-coreload-5', 'Ramp coreload 5', STRING),
        _s('ramp-coreload-6', 'Ramp coreload 6', STRING),
        _s('ramp-coreload-7', 'Ramp coreload 7', STRING),
    ),
)

MEMORY = Module(
    'memory',
    'internal/memory',
    'RAM and swap, as a bar, a ramp or a label.',
    (
        _s('interval', 'Interval', FLOAT),
        _s('warn-percentage', 'Warn percentage', INT),
        _s('format', 'Format', STRING, note='A polybar format string: <tag> names, %{...} formatting and text.'),
        _s('label', 'Label', STRING),
        _s('label-warn', 'Label warn', STRING),
        _s('bar-used-indicator', 'Bar used indicator', STRING),
        _s('bar-used-width', 'Bar used width', INT),
        _s('bar-used-foreground-0', 'Bar used foreground 0', STRING),
        _s('bar-used-foreground-1', 'Bar used foreground 1', STRING),
        _s('bar-used-foreground-2', 'Bar used foreground 2', STRING),
        _s('bar-used-foreground-3', 'Bar used foreground 3', STRING),
        _s('bar-used-fill', 'Bar used fill', STRING),
        _s('bar-used-empty', 'Bar used empty', STRING),
        _s('bar-used-empty-foreground', 'Bar used empty foreground', COLOR),
        _s('ramp-used-0', 'Ramp used 0', STRING),
        _s('ramp-used-1', 'Ramp used 1', STRING),
        _s('ramp-used-2', 'Ramp used 2', STRING),
        _s('ramp-used-3', 'Ramp used 3', STRING),
        _s('ramp-used-4', 'Ramp used 4', STRING),
        _s('ramp-used-5', 'Ramp used 5', STRING),
        _s('ramp-used-6', 'Ramp used 6', STRING),
        _s('ramp-used-7', 'Ramp used 7', STRING),
        _s('ramp-free-0', 'Ramp free 0', STRING),
        _s('ramp-free-1', 'Ramp free 1', STRING),
        _s('ramp-free-2', 'Ramp free 2', STRING),
        _s('ramp-free-3', 'Ramp free 3', STRING),
        _s('ramp-free-4', 'Ramp free 4', STRING),
        _s('ramp-free-5', 'Ramp free 5', STRING),
        _s('ramp-free-6', 'Ramp free 6', STRING),
        _s('ramp-free-7', 'Ramp free 7', STRING),
    ),
)

DATE = Module(
    'date',
    'internal/date',
    'The date, the time, or both. There is no separate clock module: a clock is [module/date] with a time label.',
    (
        _s('interval', 'Interval', FLOAT),
        _s('date', 'Date', STRING, note='strftime, not a polybar format string.'),
        _s('time', 'Time', STRING, note='strftime, not a polybar format string.'),
        _s('date-alt', 'Date alt', STRING, note='strftime, shown while the toggled state is on.'),
        _s('time-alt', 'Time alt', STRING, note='strftime, shown while the toggled state is on.'),
        _s('format', 'Format', STRING, note='A polybar format string: <tag> names, %{...} formatting and text.'),
        _s('format-background', 'Format background', COLOR),
        _s('format-foreground', 'Format foreground', COLOR),
        _s('label', 'Label', STRING),
        _s('label-font', 'Label font', STRING),
        _s('label-foreground', 'Label foreground', COLOR),
    ),
)

BATTERY = Module(
    'battery',
    'internal/battery',
    'Capacity, state, and the animations for charging and low power.',
    (
        _s('full-at', 'Full at', INT, note='Percentage at which the battery counts as full.'),
        _s('low-at', 'Low at', INT, note='Percentage at which the battery counts as low.'),
        _s('battery', 'Battery', STRING, note='The sysfs battery name, BAT0 by default.'),
        _s('adapter', 'Adapter', STRING, note='The sysfs adapter name, ADP1 by default.'),
        _s('poll-interval', 'Poll interval', FLOAT),
        _s('time-format', 'Time format', STRING, note='strftime, used for the time left while charging or discharging.'),
        _s('format-charging', 'Format charging', STRING),
        _s('format-discharging', 'Format discharging', STRING),
        _s('label-charging', 'Label charging', STRING),
        _s('label-discharging', 'Label discharging', STRING),
        _s('label-full', 'Label full', STRING),
        _s('label-low', 'Label low', STRING),
        _s('ramp-capacity-0', 'Ramp capacity 0', STRING),
        _s('ramp-capacity-1', 'Ramp capacity 1', STRING),
        _s('ramp-capacity-2', 'Ramp capacity 2', STRING),
        _s('ramp-capacity-3', 'Ramp capacity 3', STRING),
        _s('ramp-capacity-4', 'Ramp capacity 4', STRING),
        _s('bar-capacity-width', 'Bar capacity width', INT),
        _s('animation-charging-0', 'Animation charging 0', STRING),
        _s('animation-charging-1', 'Animation charging 1', STRING),
        _s('animation-charging-2', 'Animation charging 2', STRING),
        _s('animation-charging-3', 'Animation charging 3', STRING),
        _s('animation-charging-4', 'Animation charging 4', STRING),
        _s('animation-charging-framerate', 'Animation charging framerate', INT),
        _s('animation-discharging-0', 'Animation discharging 0', STRING),
        _s('animation-discharging-1', 'Animation discharging 1', STRING),
        _s('animation-discharging-2', 'Animation discharging 2', STRING),
        _s('animation-discharging-3', 'Animation discharging 3', STRING),
        _s('animation-discharging-4', 'Animation discharging 4', STRING),
        _s('animation-discharging-framerate', 'Animation discharging framerate', INT),
        _s('animation-low-0', 'Animation low 0', STRING),
        _s('animation-low-1', 'Animation low 1', STRING),
        _s('animation-low-framerate', 'Animation low framerate', INT),
    ),
)

NETWORK = Module(
    'network',
    'internal/network',
    'Link state, signal and transfer speeds.',
    (
        _s('interface', 'Interface', STRING),
        _s('interface-type', 'Interface type', ENUM, values=('wired', 'wireless')),
        _s('interval', 'Interval', FLOAT),
        _s('udspeed-minwidth', 'Udspeed minwidth', INT, note='Minimum width of the speed number, in characters.'),
        _s('accumulate-stats', 'Accumulate stats', BOOL),
        _s('unknown-as-up', 'Unknown as up', BOOL),
        _s('speed-unit', 'Speed unit', STRING, note='B/s, kB/s, KB/s, MB/s or GB/s; polybar hands it to the speed formatter.'),
        _s('format-connected', 'Format connected', STRING),
        _s('format-disconnected', 'Format disconnected', STRING),
        _s('format-packetloss', 'Format packetloss', STRING),
        _s('label-connected', 'Label connected', STRING),
        _s('label-connected-foreground', 'Label connected foreground', COLOR),
        _s('label-disconnected', 'Label disconnected', STRING),
        _s('label-disconnected-foreground', 'Label disconnected foreground', COLOR),
        _s('ramp-signal-0', 'Ramp signal 0', STRING),
        _s('ramp-signal-1', 'Ramp signal 1', STRING),
        _s('ramp-signal-2', 'Ramp signal 2', STRING),
        _s('ramp-signal-3', 'Ramp signal 3', STRING),
        _s('ramp-signal-4', 'Ramp signal 4', STRING),
        _s('ramp-signal-5', 'Ramp signal 5', STRING),
        _s('animation-packetloss-0', 'Animation packetloss 0', STRING),
        _s('animation-packetloss-0-foreground', 'Animation packetloss 0 foreground', COLOR),
        _s('animation-packetloss-1', 'Animation packetloss 1', STRING),
        _s('animation-packetloss-1-foreground', 'Animation packetloss 1 foreground', COLOR),
        _s('animation-packetloss-framerate', 'Animation packetloss framerate', INT),
    ),
)

PULSEAUDIO = Module(
    'pulseaudio',
    'internal/pulseaudio',
    'Volume, mute state and the sink.',
    (
        _s('use-ui-max', 'Use ui max', BOOL),
        _s('interval', 'Interval', FLOAT),
        _s('reverse-scroll', 'Reverse scroll', BOOL),
        _s('format-volume', 'Format volume', STRING),
        _s('label-muted', 'Label muted', STRING),
        _s('label-muted-foreground', 'Label muted foreground', COLOR),
        _s('ramp-volume-0', 'Ramp volume 0', STRING),
        _s('ramp-volume-1', 'Ramp volume 1', STRING),
        _s('ramp-volume-2', 'Ramp volume 2', STRING),
        _s('click-right', 'Click right', STRING),
    ),
)

BACKLIGHT = Module(
    'backlight',
    'internal/backlight',
    'Screen brightness through a sysfs backlight device.',
    (
        _s('card', 'Card', STRING, note='The backlight device under /sys/class/backlight.'),
        _s('use-actual-brightness', 'Use actual brightness', BOOL),
        _s('poll-interval', 'Poll interval', FLOAT),
        _s('enable-scroll', 'Enable scroll', BOOL),
        _s('scroll-interval', 'Scroll interval', FLOAT),
        _s('format', 'Format', STRING, note='A polybar format string: <tag> names, %{...} formatting and text.'),
        _s('label', 'Label', STRING),
        _s('ramp-0', 'Ramp 0', STRING),
        _s('ramp-1', 'Ramp 1', STRING),
        _s('ramp-2', 'Ramp 2', STRING),
        _s('ramp-3', 'Ramp 3', STRING),
        _s('ramp-4', 'Ramp 4', STRING),
        _s('bar-width', 'Bar width', INT),
        _s('bar-indicator', 'Bar indicator', STRING),
        _s('bar-fill', 'Bar fill', STRING),
        _s('bar-empty', 'Bar empty', STRING),
    ),
)

I3 = Module(
    'i3',
    'internal/i3',
    'i3 workspaces, with their own click and scroll behaviour.',
    (
        _s('scroll-up', 'Scroll up', STRING),
        _s('scroll-down', 'Scroll down', STRING),
        _s('pin-workspaces', 'Pin workspaces', BOOL),
        _s('show-urgent', 'Show urgent', BOOL),
        _s('strip-wsnumbers', 'Strip wsnumbers', BOOL),
        _s('index-sort', 'Index sort', BOOL),
        _s('enable-click', 'Enable click', BOOL),
        _s('enable-scroll', 'Enable scroll', BOOL),
        _s('wrapping-scroll', 'Wrapping scroll', BOOL),
        _s('reverse-scroll', 'Reverse scroll', BOOL),
        _s('fuzzy-match', 'Fuzzy match', BOOL),
        _s('ws-icon-0', 'Ws icon 0', STRING),
        _s('ws-icon-1', 'Ws icon 1', STRING),
        _s('ws-icon-2', 'Ws icon 2', STRING),
        _s('ws-icon-3', 'Ws icon 3', STRING),
        _s('ws-icon-4', 'Ws icon 4', STRING),
        _s('ws-icon-default', 'Ws icon default', STRING),
        _s('format', 'Format', STRING, note='A polybar format string: <tag> names, %{...} formatting and text.'),
        _s('label-mode', 'Label mode', STRING),
        _s('label-mode-padding', 'Label mode padding', INT),
        _s('label-mode-background', 'Label mode background', COLOR),
        _s('label-focused', 'Label focused', STRING),
        _s('label-focused-foreground', 'Label focused foreground', COLOR),
        _s('label-focused-background', 'Label focused background', COLOR),
        _s('label-focused-underline', 'Label focused underline', STRING),
        _s('label-focused-padding', 'Label focused padding', INT),
        _s('label-unfocused', 'Label unfocused', STRING),
        _s('label-unfocused-padding', 'Label unfocused padding', INT),
        _s('label-visible', 'Label visible', STRING),
        _s('label-visible-underline', 'Label visible underline', STRING),
        _s('label-visible-padding', 'Label visible padding', INT),
        _s('label-urgent', 'Label urgent', STRING),
        _s('label-urgent-foreground', 'Label urgent foreground', COLOR),
        _s('label-urgent-background', 'Label urgent background', COLOR),
        _s('label-urgent-padding', 'Label urgent padding', INT),
        _s('label-separator', 'Label separator', STRING),
        _s('label-separator-padding', 'Label separator padding', INT),
        _s('label-separator-foreground', 'Label separator foreground', COLOR),
        _s('counter', 'Counter', STRING),
    ),
)

XWORKSPACES = Module(
    'xworkspaces',
    'internal/xworkspaces',
    'EWMH workspaces, for a window manager that is not i3.',
    (
        _s('pin-workspaces', 'Pin workspaces', BOOL),
        _s('group-by-monitor', 'Group by monitor', BOOL),
        _s('enable-click', 'Enable click', BOOL),
        _s('enable-scroll', 'Enable scroll', BOOL),
        _s('reverse-scroll', 'Reverse scroll', BOOL),
        _s('icon-0', 'Icon 0', STRING),
        _s('icon-1', 'Icon 1', STRING),
        _s('icon-2', 'Icon 2', STRING),
        _s('icon-3', 'Icon 3', STRING),
        _s('icon-4', 'Icon 4', STRING),
        _s('icon-default', 'Icon default', STRING),
        _s('format', 'Format', STRING, note='A polybar format string: <tag> names, %{...} formatting and text.'),
        _s('label-monitor', 'Label monitor', STRING),
        _s('label-active', 'Label active', STRING),
        _s('label-active-foreground', 'Label active foreground', COLOR),
        _s('label-active-background', 'Label active background', COLOR),
        _s('label-active-underline', 'Label active underline', STRING),
        _s('label-active-padding', 'Label active padding', INT),
        _s('label-occupied', 'Label occupied', STRING),
        _s('label-occupied-underline', 'Label occupied underline', STRING),
        _s('label-urgent', 'Label urgent', STRING),
        _s('label-urgent-foreground', 'Label urgent foreground', COLOR),
        _s('label-urgent-background', 'Label urgent background', COLOR),
        _s('label-urgent-underline', 'Label urgent underline', STRING),
        _s('label-urgent-padding', 'Label urgent padding', INT),
        _s('label-empty', 'Label empty', STRING),
        _s('label-empty-foreground', 'Label empty foreground', COLOR),
        _s('label-empty-padding', 'Label empty padding', INT),
    ),
)

# The keys whose value is a strftime string rather than a polybar format
# string. A format editor that treats %H as a tag turns the clock into the
# literal text "%H", which is the quiet kind of damage this list exists to stop.
STRFTIME_KEYS = {
    "date": frozenset({"date", "date-alt", "time", "time-alt"}),
    "battery": frozenset({"time-format"}),
}

# The keys whose value polybar parses as a format string, and therefore the
# only ones the tag palette may run on.
FORMAT_PREFIXES = ("format", "label", "icon", "ramp", "bar")


def is_strftime(module: "Module", key: str) -> bool:
    return key in STRFTIME_KEYS.get(module.name, frozenset())


def is_format_key(module: "Module", key: str) -> bool:
    """Whether polybar reads this key as a format string with tags in it."""
    if is_strftime(module, key):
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
    """Tags in the text that the module does not document.

    polybar prints a tag it does not know as the literal text, so these are
    marked rather than refused.
    """
    known = set(documented)
    return tuple(tag for tag in format_tags(text) if tag not in known)

# The tags each module's format string may use, from the documentation's own
# tag lists. The palette offers these; a tag outside the list is marked, not refused,
# because polybar accepts it and prints it literally.
DOCUMENTED_TAGS: dict[str, tuple[str, ...]] = {
    'cpu': ('label', 'bar-load', 'ramp-load', 'ramp-coreload', 'label-warn'),
    'memory': ('label', 'bar-used', 'bar-free', 'ramp-used', 'ramp-free', 'bar-swap-used', 'bar-swap-free', 'ramp-swap-used', 'ramp-swap-free', 'label-warn'),
    'date': ('label',),
    'battery': ('label-charging', 'bar-capacity', 'ramp-capacity', 'animation-charging', 'label-discharging', 'animation-discharging', 'label-full', 'label-low', 'animation-low'),
    'network': ('label-connected', 'ramp-signal', 'label-disconnected', 'label-packetloss', 'animation-packetloss'),
    'pulseaudio': ('label-volume', 'ramp-volume', 'bar-volume', 'label-muted'),
    'backlight': ('label', 'ramp', 'bar'),
    'i3': ('label', 'icon', 'label-state', 'label-mode'),
    'xworkspaces': ('desktop-name', 'icon', 'label-monitor', 'label-state'),
}


def documented_tags(module: Module) -> tuple[str, ...]:
    """The tags the module documents for its format strings."""
    return DOCUMENTED_TAGS.get(module.name, ())


MODULES: tuple[Module, ...] = (CPU, MEMORY, DATE, BATTERY, NETWORK, PULSEAUDIO, BACKLIGHT, I3, XWORKSPACES)
BY_NAME = {module.name: module for module in MODULES}
BY_TYPE = {module.type: module for module in MODULES}


def module_for(type_value: str) -> Module | None:
    """The module a type = value names, e.g. internal/cpu."""
    return BY_TYPE.get(type_value.strip())


def names() -> tuple[str, ...]:
    return tuple(module.name for module in MODULES)


def option(module: Module, key: str) -> Setting | None:
    for setting in module.settings:
        if setting.name == key:
            return setting
    return None
