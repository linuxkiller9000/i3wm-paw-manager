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
    Availability,
    Change,
    Plan,
    PresetError,
    Row,
    Skip,
    Written,
)
from .components import COMPONENTS, Component, known, label, names

__all__ = [
    "Adapter",
    "AdapterBase",
    "Availability",
    "Change",
    "COMPONENTS",
    "Component",
    "Plan",
    "PresetError",
    "Row",
    "Skip",
    "Written",
    "known",
    "label",
    "names",
]
