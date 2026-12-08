"""The adapters this build owns: i3, picom, polybar and dunst.

The other tools a look can name (rofi, the terminal, GTK and xsettings, icons,
cursors, the wallpaper) are built elsewhere and plug in through the same
interface. A tool with no adapter here is not silently ignored: the engine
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
from ..adapter import Adapter
from .dunst import DunstAdapter
from .i3 import I3Adapter
from .picom import PicomAdapter
from .polybar import PolybarAdapter

__all__ = [
    "CLASSES",
    "DunstAdapter",
    "I3Adapter",
    "PicomAdapter",
    "PolybarAdapter",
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
    for tool, session_class in SESSIONS.items():
        discovery = found.get(tool)
        if discovery is None or discovery.primary is None or not discovery.exists:
            adapters[tool] = CLASSES[tool](None, guard)
            continue
        adapters[tool] = CLASSES[tool](session_class(discovery, guard), guard)
    return adapters
