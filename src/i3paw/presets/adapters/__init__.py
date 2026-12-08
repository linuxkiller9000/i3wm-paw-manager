"""Every adapter a look can reach, on the configs this machine has.

i3, picom, polybar and dunst live here; rofi, the terminal, GTK with xsettings,
icons, cursors and the wallpaper bring their own sessions and are registered
beside them, so a look that names any of the eight lands instead of being
skipped. A tool with no adapter is not silently ignored either: the engine
reports its entries as skipped, with the tool named, which is what the diff
shows.
"""

from __future__ import annotations

from ...config import paths
from ...config.backup import Guard
from ...tools.dunst import DunstSession
from ...tools.i3 import I3Session
from ...tools.picom import PicomSession
from ...tools.polybar import PolybarSession
from ...tools.rofi import RofiAdapter, RofiSession, discover_rofi
from ..adapter import Adapter
from ..gtk_adapter import GtkAdapter
from ..terminal_adapter import TerminalAdapter
from ..wallpaper_adapter import WallpaperAdapter
from .dunst import DunstAdapter
from .i3 import I3Adapter
from .picom import PicomAdapter
from .polybar import PolybarAdapter

__all__ = [
    "CLASSES",
    "DunstAdapter",
    "GtkAdapter",
    "I3Adapter",
    "PicomAdapter",
    "PolybarAdapter",
    "RofiAdapter",
    "TerminalAdapter",
    "WallpaperAdapter",
    "build",
]

CLASSES = {
    "i3": I3Adapter,
    "picom": PicomAdapter,
    "polybar": PolybarAdapter,
    "dunst": DunstAdapter,
}

# i3 is built separately because its session takes no extra keyword arguments.
SESSIONS = {
    "picom": PicomSession,
    "polybar": PolybarSession,
    "dunst": DunstSession,
}


def build(*, env=None, home=None, guard: Guard | None = None) -> dict[str, Adapter]:
    """Every adapter this build has, on the configs this machine actually has.

    A tool that is not installed, or has no config to read, still gets an
    adapter, with no session: the engine then reports its entries as skipped
    with the reason, instead of dropping them.
    """
    found = paths.discover_all(env=env, home=home)
    guard = guard if guard is not None else Guard(env=env, home=home)
    adapters: dict[str, Adapter] = {}

    i3 = found.get("i3")
    adapters["i3"] = I3Adapter(
        I3Session(i3, guard) if i3 is not None and i3.primary is not None else None,
        guard,
    )
    # rofi, GTK, the terminal and the wallpaper each build their own session from
    # the guard and the environment, and each answers availability itself: no
    # binary, no config, no theme directory are all reasons to report a skip with
    # the tool named, not reasons to leave the adapter out.
    rofi = discover_rofi(env=env, home=home, overrides=paths.load_overrides(env, home))
    # the session is built whether or not the file is there: it answers "no
    # config.rasi to edit" itself, and a session-less rofi adapter has no
    # availability to report at all.
    adapters["rofi"] = RofiAdapter(RofiSession(rofi, guard, env=env, home=home))
    gtk = GtkAdapter(guard=guard, env=env, home=home)
    # one adapter, three names: GTK's own settings, the icon theme and the
    # cursor theme are the same settings.ini, and the engine looks an asset up
    # by the component it belongs to.
    adapters["gtk"] = gtk
    adapters["icons"] = gtk
    adapters["cursors"] = gtk
    adapters["terminal"] = TerminalAdapter(guard=guard, env=env, home=home)
    adapters["wallpaper"] = WallpaperAdapter(guard=guard)

    for tool, session_class in SESSIONS.items():
        discovery = found.get(tool)
        if discovery is None or discovery.primary is None or not discovery.exists:
            adapters[tool] = CLASSES[tool](None, guard)
            continue
        adapters[tool] = CLASSES[tool](session_class(discovery, guard), guard)
    return adapters
