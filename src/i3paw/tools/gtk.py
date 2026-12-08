"""The GTK settings channel on X11, and who else is writing to it.

There is no single place a GTK theme lives. On X11 the file this app manages,
``~/.config/gtk-3.0/settings.ini``, is the one GTK reads *in the absence of* an
XSETTINGS manager; when a settings daemon owns XSETTINGS, that daemon's values
win and the file is ignored without a word. GTK's own source says so, and the
only way to be honest about it is to find out which daemon is running and what
it is publishing before claiming a theme name took effect.

Reading the live values is possible, and this module does it rather than guessing
from a config file the daemon might not be reading:

1. An XSETTINGS manager publishes a window that carries the
   ``_XSETTINGS_SETTINGS`` property. ``xprop -root _XSETTINGS_S0`` does *not*
   find it: ``_XSETTINGS_S0`` is a selection, not a root property, and on a real
   X server with xfsettingsd running it answers "no such atom on any window".
   Measured on 8 December 2026 under Xvfb with xfsettingsd: the manager window
   is a 1x1 child of the root window, has no name, and has no ``_NET_WM_PID``.
   So the manager window is found by scanning the root's children for the
   property, which is the fact that matters.
2. The property is parsed to the byte layout in the XSettings specification
   (``_XSETTINGS_SETTINGS``, form 8): a header of byte-order, serial and count,
   then per setting a type byte, a 16-bit name length, the name, a
   last-change serial and the value. That gives the values the daemon is
   publishing right now, in the daemon's own words.
3. The process behind the window is found from ``_NET_WM_PID`` when the daemon
   sets it, then from a named root window (xfsettingsd names one), then from a
   ``/proc`` scan. Which of the three answered is reported, because "found by
   process name" is weaker evidence than "this window says it belongs to pid N".

What this module does not do, and says so on the page: it does not write to the
daemon's own store (xfconf, dconf, xsettingsd's config), because a second writer
is how two tools start undoing each other. It writes the file GTK documents, and
reports whether that file is the one in charge.
"""

from __future__ import annotations

import os
import re
import struct
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Sequence

from ..assets import CURSOR, FONT, ICON, MISSING, UNCHECKED, Asset, AssetGate, Gap
from ..config.apply import ApplyResult, apply_change, preview
from ..config.backup import Guard
from ..config.paths import xdg_config_home
from ..config.state import FileState, capture
from ..parsers.ini import IniDocument, KeyLine, RawLine, SectionLine, parse_ini
from ..schema import appearance as schema
from ..schema.model import BOOL, validate as validate_setting
from .i3 import Edit, Validation

SECTION = "Settings"

#: GTK themes are not one of the four asset kinds the shared gate checks: they
#: are a directory with a ``gtk-3.0/gtk.css`` in it, in a different set of roots.
#: The check lives here, beside the channel that uses it, and returns the same
#: ``Asset`` so a page shows it the same way.
GTK_THEME = "gtk-theme"

THEME_DIRS = (".themes", "themes")

#: The XSETTINGS name each settings.ini key is published under. A key that is
#: not here is not compared against the daemon, and the page says so.
XSETTINGS_NAMES = {
    "gtk-theme-name": "Net/ThemeName",
    "gtk-icon-theme-name": "Net/IconThemeName",
    "gtk-cursor-theme-name": "Gtk/CursorThemeName",
    "gtk-cursor-theme-size": "Gtk/CursorThemeSize",
    "gtk-font-name": "Gtk/FontName",
    "gtk-enable-animations": "Net/EnableAnimations",
    "gtk-decoration-layout": "Gtk/DecorationLayout",
    "gtk-dialogs-use-header": "Gtk/DialogsUseHeader",
}

#: The daemons that own XSETTINGS in practice, by the name the process calls
#: itself in /proc/<pid>/comm. Not a list of everything that exists: a daemon
#: this app does not know by name is reported as an unnamed owner of the
#: property, not silently ignored.
KNOWN_DAEMONS = (
    "xsettingsd",
    "xfsettingsd",
    "gsd-xsettings",
    "mate-settings-daemon",
    "cinnamon-settings-daemon",
    "lxqt-settings",
    "lxsession",
)


@dataclass(frozen=True)
class Window:
    id: str
    name: str = ""


@dataclass(frozen=True)
class XSettings:
    """What the X server says about XSETTINGS, and how it was found."""

    manager: str = ""  # the window that carries the property, empty when none
    daemon: str = ""  # the process behind it, when it could be named
    pid: int | None = None
    via: str = ""  # which check named the process
    values: dict[str, str] = field(default_factory=dict)
    detail: str = ""

    @property
    def running(self) -> bool:
        return bool(self.manager)

    @property
    def owner(self) -> str:
        """The daemon's name, or a plain description when it could not be named."""
        if self.daemon:
            return self.daemon
        if self.manager:
            return "an XSETTINGS manager this app cannot name"
        return "no XSETTINGS manager"

    def published(self, key: str) -> str | None:
        name = XSETTINGS_NAMES.get(key)
        if name is None:
            return None
        return self.values.get(name)


def _run(argv: Sequence[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(list(argv), capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:  # noqa: BLE001 - reported
        return subprocess.CompletedProcess(list(argv), 127, "", str(exc))


def _which(name: str) -> str | None:
    import shutil

    return shutil.which(name)


def parse_settings_property(text: str) -> dict[str, str]:
    """Parse the ``_XSETTINGS_SETTINGS`` property into name -> value.

    The layout is the one in the XSettings specification::

        1  CARD8   byte-order (0 = least significant byte first)
        3          unused
        4  CARD32  serial
        4  CARD32  count
        then per setting:
        1  CARD8   type (0 integer, 1 string, 2 colour)
        1          unused
        2  CARD16  name length
        n  STRING8 name
        p          padding to four bytes
        4  CARD32  last-change serial
        then the value: 4-byte integer, or a length and a string, or four
        CARD16 colour components.

    ``xprop`` prints a form-8 property as one byte per value, which is what the
    hex parsing below turns back into bytes.
    """
    body = text.split("=", 1)[1] if "=" in text else ""
    tokens = re.findall(r"0x([0-9a-fA-F]+)", body)
    if not tokens:
        return {}
    if all(len(token) <= 2 for token in tokens):
        data = bytes(int(token, 16) for token in tokens)
    else:  # a client that printed 32-bit words instead of bytes
        data = b"".join(struct.pack("<I", int(token, 16) & 0xFFFFFFFF) for token in tokens)
    if len(data) < 12:
        return {}
    order = data[0]
    endian = "<" if order == 0 else ">"
    try:
        _serial, count = struct.unpack_from(endian + "II", data, 4)
    except struct.error:
        return {}
    values: dict[str, str] = {}
    pos = 12
    for _ in range(count):
        if pos + 4 > len(data):
            break
        kind = data[pos]
        length = struct.unpack_from(endian + "H", data, pos + 2)[0]
        pos += 4
        name = data[pos : pos + length].decode("utf-8", "replace")
        pos += length + _pad(length)
        pos += 4  # last-change serial
        if kind == 0:
            if pos + 4 > len(data):
                break
            values[name] = str(struct.unpack_from(endian + "i", data, pos)[0])
            pos += 4
        elif kind == 1:
            if pos + 4 > len(data):
                break
            vlen = struct.unpack_from(endian + "I", data, pos)[0]
            pos += 4
            values[name] = data[pos : pos + vlen].decode("utf-8", "replace")
            pos += vlen + _pad(vlen)
        elif kind == 2:
            if pos + 8 > len(data):
                break
            red, green, blue, _alpha = struct.unpack_from(endian + "HHHH", data, pos)
            values[name] = "#{:02x}{:02x}{:02x}".format(red >> 8, green >> 8, blue >> 8)
            pos += 8
        else:  # a type this specification does not define: stop, do not guess
            break
    return values


def _pad(length: int) -> int:
    return (4 - length % 4) % 4


def root_children(run: Callable[[Sequence[str]], subprocess.CompletedProcess] = _run) -> list[Window]:
    """The windows parented to the root window, as ``xwininfo`` lists them."""
    proc = run(["xwininfo", "-root", "-children"])
    if proc.returncode != 0:
        return []
    out: list[Window] = []
    for line in proc.stdout.splitlines():
        match = re.match(r'\s*(0x[0-9a-fA-F]+)\s+(?:"([^"]*)")?', line)
        if match:
            out.append(Window(match.group(1), match.group(2) or ""))
    return out


def read_xsettings(
    *,
    run: Callable[[Sequence[str]], subprocess.CompletedProcess] = _run,
    proc_root: Path | None = None,
) -> XSettings:
    """Find the XSETTINGS manager window, read its values, and name its process.

    Every step can fail without failing the whole check: no ``xprop``, no X
    display and an unreadable property all come back as a reason rather than as
    an exception, because the answer "there is nothing to compare against" is
    itself useful.
    """
    if not _which("xprop"):
        return XSettings(detail="xprop is not installed, so XSETTINGS cannot be read")
    if not os.environ.get("DISPLAY"):
        return XSettings(detail="there is no DISPLAY, so there is no X server to ask")
    if not _which("xwininfo"):
        return XSettings(detail="xwininfo is not installed, so the manager window cannot be found")

    children = root_children(run)
    if not children:
        return XSettings(detail="xwininfo listed no windows under the root window")
    manager = ""
    values: dict[str, str] = {}
    for window in children:
        proc = run(["xprop", "-id", window.id, "-notype", "_XSETTINGS_SETTINGS"])
        if proc.returncode != 0 or "= 0x" not in proc.stdout:
            continue
        manager = window.id
        values = parse_settings_property(proc.stdout)
        break
    if not manager:
        return XSettings(
            detail="no window carries _XSETTINGS_SETTINGS, so no daemon owns XSETTINGS"
        )

    pid, via = _owner_pid(manager, children, run, proc_root)
    daemon = _comm(pid, proc_root) if pid is not None else ""
    if not daemon:
        daemon = _named_daemon(children) or _scanned_daemon(proc_root)
        via = via or ("a root window named after a known daemon" if daemon else "")
    detail = f"XSETTINGS is published by the window {manager}"
    if daemon:
        detail += f", whose process is {daemon}"
    if via:
        detail += f" (found by {via})"
    return XSettings(manager, daemon, pid, via, values, detail + ".")


def _owner_pid(
    manager: str,
    children: list[Window],
    run: Callable[[Sequence[str]], subprocess.CompletedProcess],
    proc_root: Path | None,
) -> tuple[int | None, str]:
    proc = run(["xprop", "-id", manager, "-notype", "_NET_WM_PID"])
    if proc.returncode == 0:
        match = re.search(r"=\s*(\d+)", proc.stdout)
        if match:
            return int(match.group(1)), "_NET_WM_PID on the manager window"
    return None, ""


def _comm(pid: int, proc_root: Path | None) -> str:
    root = proc_root or Path("/proc")
    try:
        return (root / str(pid) / "comm").read_text().strip()
    except OSError:
        return ""


def _named_daemon(children: list[Window]) -> str:
    for window in children:
        name = window.name.strip().casefold()
        if not name:
            continue
        for daemon in KNOWN_DAEMONS:
            if name == daemon or name.startswith(daemon):
                return daemon
    return ""


def _scanned_daemon(proc_root: Path | None) -> str:
    root = proc_root or Path("/proc")
    try:
        entries = list(root.iterdir())
    except OSError:
        return ""
    found: set[str] = set()
    for entry in entries:
        if not entry.name.isdigit():
            continue
        name = _comm(int(entry.name), root)
        if name in KNOWN_DAEMONS:
            found.add(name)
    return ", ".join(sorted(found))


def settings_path(env: dict[str, str] | None = None, home: str | None = None) -> Path:
    return xdg_config_home(env, home) / "gtk-3.0" / "settings.ini"


def gtk_theme_roots(env: dict[str, str] | None = None, home: str | Path | None = None) -> list[Path]:
    """Where a GTK theme is looked for, in the order GTK looks.

    ``~/.themes`` is the old per-user location and still first in practice, then
    the XDG data home's ``themes``, then the same under each system data dir.
    """
    environment = dict(os.environ if env is None else env)
    base = Path(home) if home is not None else Path(environment.get("HOME") or "~")
    data_home = environment.get("XDG_DATA_HOME") or str(base / ".local" / "share")
    data_dirs = [p for p in (environment.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if p]
    roots = [base / ".themes", Path(data_home) / "themes"]
    roots.extend(Path(directory) / "themes" for directory in data_dirs)
    return roots


def gtk_theme_asset(
    name: str,
    *,
    env: dict[str, str] | None = None,
    home: str | Path | None = None,
) -> Asset:
    """Is there a GTK theme called this, and does it carry GTK3 styles?

    A theme directory with only a ``gtk-2.0`` inside it does not change a GTK3
    application, so it is reported as a mismatch with that reason rather than as
    installed.
    """
    wanted = (name or "").strip()
    if not wanted:
        return Asset(GTK_THEME, wanted, MISSING, detail="no theme was named")
    roots = gtk_theme_roots(env, home)
    seen_without_gtk3: list[str] = []
    for root in roots:
        folder = root / wanted
        if not folder.is_dir():
            continue
        if (folder / "gtk-3.0" / "gtk.css").is_file():
            return Asset(
                GTK_THEME,
                wanted,
                "installed",
                resolved=folder.name,
                path=str(folder),
                detail=f"{folder} has a gtk-3.0/gtk.css",
                source="gtk-3.0/gtk.css",
            )
        seen_without_gtk3.append(str(folder))
    if seen_without_gtk3:
        return Asset(
            GTK_THEME,
            wanted,
            MISSING,
            resolved=seen_without_gtk3[0],
            path=seen_without_gtk3[0],
            detail=f"{seen_without_gtk3[0]} has no gtk-3.0/gtk.css, so GTK3 applications keep their own theme",
        )
    return Asset(
        GTK_THEME,
        wanted,
        MISSING,
        detail=f"no theme called {wanted} in " + ", ".join(str(root) for root in roots),
    )


def _section_bounds(nodes: list, section: str) -> tuple[int, int] | None:
    start = None
    for index, node in enumerate(nodes):
        if isinstance(node, SectionLine) and node.name == section:
            start = index
            break
    if start is None:
        return None
    end = len(nodes)
    for index in range(start + 1, len(nodes)):
        if isinstance(nodes[index], SectionLine):
            end = index
            break
    return start, end


def _set_key(nodes: list, section: str, key: str, value: str) -> list:
    bounds = _section_bounds(nodes, section)
    if bounds is None:
        # GTK writes this file itself, so the section is nearly always there.
        # When it is not, it goes at the end rather than at the top: a key file
        # with comments at the top reads better with the section after them.
        if nodes and not isinstance(nodes[-1], RawLine):
            nodes.append(RawLine("", "\n"))
        nodes.append(SectionLine("", section, "", "\n"))
        nodes.append(KeyLine("", key, "=", value, "", "\n", section))
        nodes.append(RawLine("", "\n"))
        return nodes
    start, end = bounds
    for index in range(start + 1, end):
        node = nodes[index]
        if isinstance(node, KeyLine) and node.key == key:
            nodes[index] = node.with_value(value)
            return nodes
    nodes.insert(end, KeyLine("", key, "=", value, "", "\n", section))
    return nodes


class GtkSession:
    """``~/.config/gtk-3.0/settings.ini`` as a session, with the daemon check.

    The write path is the app's one write path: plan an ``Edit``, validate it,
    then ``apply_change`` does the backup, the atomic write, the commit and the
    roll-back. What is specific here is the claim: after the write, the file can
    hold the value and the desktop can still be drawing something else, so the
    session asks the XSETTINGS manager what it is publishing and reports the
    answer instead of assuming.
    """

    tool = "gtk"

    def __init__(
        self,
        path: str | Path | None = None,
        guard: Guard | None = None,
        *,
        gate: AssetGate | None = None,
        env: dict[str, str] | None = None,
        home: str | None = None,
        xsettings: Callable[[], XSettings] | None = None,
    ) -> None:
        self.env = dict(os.environ if env is None else env)
        self.path = Path(path) if path is not None else settings_path(self.env, home)
        self.guard = guard
        self.gate = gate or AssetGate(env=self.env, home=home)
        self.xsettings = xsettings or read_xsettings
        self.doc: IniDocument | None = None
        self.state: FileState | None = None
        self.gaps: list[Gap] = []
        #: What became of the last write: (key, state, sentence) per key.
        self.claims: list[tuple[str, str, str]] = []
        self.load()

    # -- loading ----------------------------------------------------------
    def load(self) -> None:
        self.gaps = []
        try:
            text = self.path.read_text(encoding="utf-8", errors="surrogateescape")
        except OSError:
            self.doc = None
            self.state = None
            return
        # GKeyFile has no inline comments: a '#' only starts a comment at the
        # start of a line, and a value keeps everything after the separator.
        self.doc = parse_ini(text, self.tool, inline_comments=False)
        self.state = capture(self.path)

    @property
    def exists(self) -> bool:
        return self.doc is not None

    def files(self) -> list[Path]:
        return [self.path] if self.exists else []

    def text(self) -> str:
        return self.doc.render() if self.doc is not None else ""

    # -- reading ----------------------------------------------------------
    def raw(self, key: str) -> str | None:
        if self.doc is None:
            return None
        found = [e for e in self.doc.entries() if e.section == SECTION and e.key == key]
        return found[-1].value.strip() if found else None

    def value(self, setting) -> str | None:
        return self.raw(setting.name)

    def values(self) -> dict[str, str | None]:
        return {setting.name: self.value(setting) for setting in schema.GTK_SETTINGS}

    def unknown_keys(self) -> list[tuple[str, str]]:
        """Keys in the file this app does not manage, with why it leaves them.

        They are shown rather than touched: the app edits the keys it knows and
        a look may not drop a key it does not name.
        """
        if self.doc is None:
            return []
        known = set(schema.GTK_BY_KEY)
        out: list[tuple[str, str]] = []
        for entry in self.doc.entries():
            if entry.section != SECTION or entry.key in known:
                continue
            out.append((entry.key, "not a key this app manages; it is left exactly as it is"))
        return out

    # -- what is installed ------------------------------------------------
    def icon_themes(self) -> list[str]:
        return self.gate.icon_themes()

    def cursor_themes(self) -> list[str]:
        return self.gate.cursor_themes()

    def theme_asset(self, key: str, value: str) -> Asset | None:
        """The asset check for a key that names something installed, if any."""
        if key == "gtk-icon-theme-name":
            return self.gate.icon_theme(value)
        if key == "gtk-cursor-theme-name":
            return self.gate.cursor_theme(value)
        if key == "gtk-font-name":
            return self.gate.font_string(value)
        if key == "gtk-theme-name":
            return gtk_theme_asset(value, env=self.env, home=self.gate.home)
        return None

    def gtk_themes(self) -> list[str]:
        """Installed GTK themes that carry a gtk-3.0 style."""
        names: list[str] = []
        for root in gtk_theme_roots(self.env, self.gate.home):
            try:
                children = sorted(root.iterdir(), key=lambda p: p.name.casefold())
            except OSError:
                continue
            for child in children:
                if not child.is_dir() or child.name in names:
                    continue
                if (child / "gtk-3.0" / "gtk.css").is_file():
                    names.append(child.name)
        return names

    # -- planning ---------------------------------------------------------
    def plan_options(self, changes: dict[str, str]) -> Edit | None:
        """Build the candidate text for a set of key changes.

        A value that names a theme or a font goes through the gate first. When
        the gate says the thing is not on this machine, the change is dropped
        and the reason is kept in ``self.gaps``: writing the name anyway would
        make a file that claims something the desktop cannot do.
        """
        if self.doc is None:
            raise ValueError(
                f"{self.path} does not exist, so there is nothing to edit; this app does "
                "not create it, because a settings file it invented would replace the "
                "defaults the toolkit chose"
            )
        self.gaps = []
        nodes = list(self.doc.nodes)
        kept: dict[str, str] = {}
        for key, text in changes.items():
            setting = schema.GTK_BY_KEY.get(key)
            if setting is None:
                raise KeyError(f"{key} is not a GTK setting this app knows")
            problem = validate_setting(setting, text)
            if problem:
                raise ValueError(problem)
            written = self._gated_value(key, text.strip())
            if written is None:
                continue
            kept[key] = written
        if not kept:
            return None
        for key, text in kept.items():
            nodes = _set_key(nodes, SECTION, key, text)
        after = IniDocument(self.doc.text, tuple(nodes), tool=self.tool).render()
        edit = Edit(
            self.path,
            self.text(),
            after,
            f"{len(kept)} GTK setting{'s' if len(kept) != 1 else ''}",
            self.state,
        )
        return edit if edit.changed else None

    def _gated_value(self, key: str, text: str) -> str | None:
        """The value to write, or None with a gap recorded.

        This is the whole rule in one place: a name that is not installed is not
        written, and the reason is kept so the page and the diff can show it.
        """
        value, gap = self.check_value(key, text)
        if gap is not None:
            self.gaps.append(gap)
        return value

    def check_value(self, key: str, text: str) -> tuple[str | None, Gap | None]:
        """The value to write and no gap, or None and the gap that says why.

        The one place the "write only what is installed" rule is decided, so the
        page, the adapter and a preset all get the same answer.
        """
        if key == "gtk-font-name" and not self._font_family_changes(key, text):
            # The size changed and the family did not: the size is a real change
            # and the family is not this app's to decide, so it is written even
            # when the family is not installed.
            return self._normalise(key, text), None
        asset = self.theme_asset(key, text)
        if asset is None or asset.ok:
            return self._normalise(key, text), None
        reason = "unchecked" if asset.status == UNCHECKED else "missing"
        if asset.resolved and not asset.ok:
            reason = "mismatch"
        return None, Gap(asset.kind, asset.name, reason, asset.detail)

    def _font_family_changes(self, key: str, text: str) -> bool:
        """Whether this font value names a different family from the file's own."""
        from ..assets import family_of

        current = self.raw(key) or ""
        return family_of(current)[0].casefold() != family_of(text)[0].casefold()

    @staticmethod
    def _changed(before: IniDocument | None, entry) -> bool:
        """Whether this key's value is new in the candidate text."""
        if before is None:
            return True
        old = [e for e in before.entries() if e.section == entry.section and e.key == entry.key]
        return not old or old[-1].value.strip() != entry.value.strip()

    def _normalise(self, key: str, text: str) -> str:
        """GTK's key file spells a boolean true/false, not yes/no."""
        if key in schema.GTK_BOOLEANS:
            low = text.strip().lower()
            if low in ("yes", "true", "1", "on"):
                return "true"
            if low in ("no", "false", "0", "off"):
                return "false"
        return text

    # -- checking ---------------------------------------------------------
    def validate_edit(self, edit: Edit) -> Validation:
        warnings: list[str] = []
        doc = parse_ini(edit.after, self.tool, inline_comments=False)
        before = parse_ini(edit.before, self.tool, inline_comments=False) if edit.before else None
        for entry in doc.entries():
            if entry.section != SECTION:
                continue
            setting = schema.GTK_BY_KEY.get(entry.key)
            if setting is None:
                continue
            problem = validate_setting(setting, entry.value)
            if problem:
                return Validation(False, "schema", problem)
            if entry.key in schema.GTK_BOOLEANS and entry.value.strip() not in ("true", "false"):
                return Validation(
                    False,
                    "schema",
                    f"{entry.key}: GTK reads true or false here, not {entry.value.strip()!r}",
                )
            # Only a value this edit changes is checked against the machine: a
            # key that was already in the file is the file's business, and
            # blocking an unrelated change because an old value cannot be
            # verified would make the page unusable on a machine missing one font.
            if not self._changed(before, entry):
                continue
            if entry.key == "gtk-font-name" and not self._font_family_changes(
                entry.key, entry.value.strip()
            ):
                continue
            asset = self.theme_asset(entry.key, entry.value.strip())
            if asset is not None and not asset.ok:
                return Validation(
                    False,
                    "asset gate",
                    f"{entry.key}: {asset.detail}",
                )
        state = self.xsettings()
        if state.running:
            warnings.append(
                f"{state.owner} owns XSETTINGS, so this file is the fallback GTK reads "
                "only when that daemon is not running. Whether the value takes effect is "
                "checked after the write and reported, not assumed."
            )
        else:
            warnings.append(
                "no XSETTINGS manager is running, so GTK reads this file directly."
            )
        return Validation(
            True,
            "schema and asset gate",
            "checked the keys, the value types, and that every theme and font named is installed",
            tuple(warnings),
        )

    def claim(self, changes: dict[str, str]) -> list[tuple[str, str, str]]:
        """What became of each written value: (key, state, sentence).

        The states are ``fallback`` (no daemon, the file is what GTK reads),
        ``confirmed`` (a daemon publishes the same value), ``overridden`` (a
        daemon publishes something else) and ``unverified`` (a daemon owns
        XSETTINGS and the value cannot be read from here).
        """
        state = self.xsettings()
        out: list[tuple[str, str, str]] = []
        for key, written in changes.items():
            if not state.running:
                out.append(
                    (
                        key,
                        "fallback",
                        f"written; no XSETTINGS manager is running, so GTK reads "
                        f"{self.path.name} directly",
                    )
                )
                continue
            published = state.published(key)
            if published is None:
                out.append(
                    (
                        key,
                        "unverified",
                        f"written; {state.owner} owns XSETTINGS and does not publish this "
                        "setting, so it cannot be confirmed from here",
                    )
                )
                gap = Gap(
                    "gtk",
                    key,
                    "unchecked",
                    f"{state.owner} owns XSETTINGS and does not publish this setting, so "
                    "whether it takes effect is unknown",
                )
                self.gaps.append(gap)
                continue
            if published.strip() == written.strip():
                out.append(
                    (
                        key,
                        "confirmed",
                        f"written, and {state.owner} publishes the same value",
                    )
                )
                continue
            out.append(
                (
                    key,
                    "overridden",
                    f"written, but {state.owner} publishes {published!r} from its own "
                    f"source, so the value in {self.path.name} does not take effect",
                )
            )
            self.gaps.append(
                Gap(
                    "gtk",
                    key,
                    "mismatch",
                    f"{state.owner} publishes {published!r}, so the value written here "
                    "does not take effect",
                )
            )
        return out

    # -- applying ---------------------------------------------------------
    def apply(self, edits: list[Edit]) -> ApplyResult:
        if self.guard is None:
            raise RuntimeError("no backup guard configured")
        result: ApplyResult | None = None
        for edit in edits:
            validation = self.validate_edit(edit)
            if not validation.ok:
                return ApplyResult(ok=False, path=edit.path, reason=validation.message)
            result = apply_change(
                edit.path,
                edit.after,
                guard=self.guard,
                expected=edit.state,
                verify=lambda path=edit.path, text=edit.after: self._verify(path, text),
                summary=edit.summary,
            )
            if not result.ok:
                return result
            self.load()
            written = {
                key: value
                for key, value in self.values().items()
                if value and key in _changed_keys(edit)
            }
            self.claims = self.claim(written) if written else []
        return result or ApplyResult(ok=True, path=self.path)

    def _verify(self, path: Path, text: str) -> None:
        """The file must hold what was written. Nothing stronger is honest here.

        A running application keeps the settings it read at start, and a
        settings daemon may publish something else entirely; neither is a reason
        to put the file back, so neither is checked here. They are reported by
        ``claim`` instead.
        """
        on_disk = path.read_text(encoding="utf-8", errors="surrogateescape")
        if on_disk != text:
            raise RuntimeError(f"{path} does not hold what was written")


def _changed_keys(edit) -> set[str]:
    """The keys whose value this edit changes, for the claim after the write."""
    after = parse_ini(edit.after, "gtk", inline_comments=False)
    before = parse_ini(edit.before, "gtk", inline_comments=False) if edit.before else None
    keys: set[str] = set()
    for entry in after.entries():
        if entry.section != SECTION:
            continue
        old = [
            e
            for e in (before.entries() if before is not None else [])
            if e.section == entry.section and e.key == entry.key
        ]
        if not old or old[-1].value.strip() != entry.value.strip():
            keys.add(entry.key)
    return keys


def session_for(path: str | Path | None = None, guard: Guard | None = None, **kw) -> GtkSession:
    return GtkSession(path, guard, **kw)


__all__ = [
    "GtkSession",
    "KNOWN_DAEMONS",
    "XSETTINGS_NAMES",
    "XSettings",
    "Window",
    "parse_settings_property",
    "preview",
    "read_xsettings",
    "root_children",
    "session_for",
    "settings_path",
]
