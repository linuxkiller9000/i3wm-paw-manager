"""``i3paw ui``: open the window on the config i3 actually reads."""

from __future__ import annotations

import sys

from ..config import paths
from ..config.backup import Guard
from ..tools.i3 import I3Session
from ..tools.picom import PicomSession
from ..tools.dunst import DunstSession
from ..tools.polybar import PolybarSession
from ..tools.rofi import RofiSession, discover_rofi


def build(*, env: dict[str, str] | None = None, home: str | None = None):
    found = paths.discover_all(env=env, home=home)
    discovery = found.get("i3")
    if discovery is None or discovery.primary is None:
        raise SystemExit("i3paw: no i3 config found; run `i3paw doctor` to see where it looked")
    guard = Guard(env=env, home=home)
    return I3Session(discovery, guard)


def build_picom(*, env: dict[str, str] | None = None, home: str | None = None):
    """The picom session, when there is a picom config to edit."""
    found = paths.discover_all(env=env, home=home)
    discovery = found.get("picom")
    if discovery is None or discovery.primary is None or not discovery.exists:
        return None
    return PicomSession(discovery, Guard(env=env, home=home))


def build_polybar(*, env: dict[str, str] | None = None, home: str | None = None):
    """The polybar session, when there is a polybar config to edit."""
    found = paths.discover_all(env=env, home=home)
    discovery = found.get("polybar")
    if discovery is None or discovery.primary is None or not discovery.exists:
        return None
    return PolybarSession(discovery, Guard(env=env, home=home))


def build_dunst(*, env: dict[str, str] | None = None, home: str | None = None):
    """The dunst session, when there is a dunst config to edit."""
    found = paths.discover_all(env=env, home=home)
    discovery = found.get("dunst")
    if discovery is None or discovery.primary is None or not discovery.exists:
        return None
    return DunstSession(discovery, Guard(env=env, home=home))


def build_terminal(*, env: dict[str, str] | None = None, home: str | None = None):
    """The terminal adapter: alacritty first, then the X resources channel."""
    from ..presets.terminal_adapter import TerminalAdapter

    return TerminalAdapter(env=env, home=home, guard=Guard(env=env, home=home))


def build_rofi(*, env: dict[str, str] | None = None, home: str | None = None):
    """The rofi session, when there is a config.rasi to edit."""
    discovery = discover_rofi(
        env=env, home=home, overrides=paths.load_overrides(env, home)
    )
    if not discovery.exists:
        return None
    return RofiSession(discovery, Guard(env=env, home=home), env=env, home=home)


def main(argv: list[str] | None = None) -> int:
    from PySide6.QtWidgets import QApplication

    from .shell import MainWindow

    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("i3paw")
    session = build()
    picom = build_picom()
    polybar = build_polybar()
    dunst = build_dunst()
    rofi = build_rofi()
    absent: dict[str, object] = {}
    for tool, found in (("picom", picom), ("polybar", polybar), ("dunst", dunst)):
        if found is None:
            absent[tool] = paths.discover(tool)
    if rofi is None:
        absent["rofi"] = discover_rofi(overrides=paths.load_overrides())
    window = MainWindow(
        session,
        session.guard,
        picom=picom,
        polybar=polybar,
        dunst=dunst,
        terminal=build_terminal(),
        rofi=rofi,
        absent=absent,
    )
    window.show()
    return app.exec()
