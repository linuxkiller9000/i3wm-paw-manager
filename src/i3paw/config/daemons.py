"""Which notification daemon is running, as far as this machine can tell.

Only one process can own org.freedesktop.Notifications, and it is not always
dunst. The app edits dunst's files either way, so the useful thing is to say
plainly what is running: if dunst is not among the running processes, nothing
will pick the change up, and if something else is running, that is why the
notifications look the way they do.

This reads process names from /proc and looks for the config files the common
daemons use. It never guesses: a daemon it does not know by name is not listed,
and "not running" is reported as "no process with that name", not as a fact
about the session.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# The daemons worth naming. A name here is what the process calls itself in
# /proc/<pid>/comm, which is not always the package name.
KNOWN = {
    "dunst": "dunst",
    "mako": "mako",
    "swaync": "swaync",
    "fnott": "fnott",
    "notify-osd": "notify-osd",
    "xfce4-notifyd": "xfce4-notifyd",
    "notification-daemon": "notification-daemon",
}

# Where each daemon's config usually lives, relative to $XDG_CONFIG_HOME (or
# ~/.config). Only the paths that exist are reported.
CONFIGS = {
    "dunst": ("dunst/dunstrc",),
    "mako": ("mako/config",),
    "swaync": ("swaync/config.json",),
    "fnott": ("fnott/fnott.ini",),
    "xfce4-notifyd": ("xfce4/notifyd/xfce4-notifyd.xml",),
}


@dataclass(frozen=True)
class Daemon:
    name: str
    pids: tuple[int, ...]


def running(proc: Path | None = None) -> list[Daemon]:
    """The known notification daemons that have a process right now."""
    root = proc or Path("/proc")
    found: dict[str, list[int]] = {}
    try:
        entries = list(root.iterdir())
    except OSError:
        return []
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            name = (entry / "comm").read_text().strip()
        except OSError:
            continue
        if name in KNOWN:
            found.setdefault(KNOWN[name], []).append(int(entry.name))
    return [Daemon(name, tuple(sorted(pids))) for name, pids in sorted(found.items())]


def config_files(daemon: str, *, env: dict[str, str] | None = None, home: str | None = None) -> list[Path]:
    """The config files of a daemon that exist on this machine."""
    environment = os.environ if env is None else env
    base = environment.get("XDG_CONFIG_HOME") or str(Path(home or environment.get("HOME") or "~") / ".config")
    out = []
    for relative in CONFIGS.get(daemon, ()):
        path = Path(base) / relative
        if path.exists():
            out.append(path)
    return out


def summary(*, env: dict[str, str] | None = None, home: str | None = None, proc: Path | None = None) -> str:
    """One line about the daemon situation, or an empty string when dunst is running."""
    found = running(proc)
    names = [daemon.name for daemon in found]
    if "dunst" in names:
        return ""
    if not names:
        return (
            "No dunst process is running and no other notification daemon this app knows "
            "was found. Changes are still written to the files, but nothing will pick them "
            "up until dunst starts."
        )
    others = ", ".join(names)
    return (
        f"dunst is not running; {others} is. Changes are written to dunst's files, and "
        f"{others} will not read them. Check that this is the daemon you mean to configure."
    )
