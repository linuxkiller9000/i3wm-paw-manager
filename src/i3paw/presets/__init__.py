"""Presets: ready made looks and saved setups, as plans and never as writers.

A preset is a list of values to set. It becomes a plan through one adapter per
tool, and `transaction.py` is the only code that writes anything. The adapters
for the four tools this app grew up with (i3, picom, polybar, dunst) live beside
this package; the interface below is what any other tool implements to be part
of a look.
"""

from .adapter import (
    Adapter,
    AdapterBase,
    Asset,
    Availability,
    Change,
    Font,
    Plan,
    PresetError,
    Row,
    Skip,
    Wallpaper,
    Written,
)
from .components import COMPONENTS, Component, known, label, names
from .document import (
    ASSET_KINDS,
    FONT_TARGETS,
    TOOLS,
    DocumentError,
    Preset,
    load,
    parse,
)

__all__ = [
    "Adapter",
    "AdapterBase",
    "Availability",
    "Change",
    "ASSET_KINDS",
    "COMPONENTS",
    "Component",
    "FONT_TARGETS",
    "TOOLS",
    "Asset",
    "DocumentError",
    "Font",
    "Plan",
    "Preset",
    "PresetError",
    "Row",
    "Skip",
    "Wallpaper",
    "Written",
    "known",
    "label",
    "load",
    "names",
    "parse",
]
