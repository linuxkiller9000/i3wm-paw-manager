"""The asset gate, as one module other adapters can call.

    from i3paw.assets import AssetGate, FONT

    gate = AssetGate()
    answer = gate.gate(FONT, "Inter")
    answer.value   # "Inter" when it is installed, None when it is not
    answer.gap     # the sentence to show when it is not

The point of one module is that every adapter treats a missing font, theme or
wallpaper the same way: the setting is left exactly as it was, and the reason is
named. An adapter that decided for itself that a substitute was close enough
would be the drift this package exists to stop.
"""

from .gate import (
    CURSOR,
    FONT,
    ICON,
    INSTALLED,
    KINDS,
    MISSING,
    UNCHECKED,
    WALLPAPER,
    Asset,
    AssetGate,
    Gap,
    Gated,
    default_gate,
    family_key,
    family_of,
)

__all__ = [
    "Asset",
    "AssetGate",
    "CURSOR",
    "FONT",
    "Gap",
    "Gated",
    "ICON",
    "INSTALLED",
    "KINDS",
    "MISSING",
    "UNCHECKED",
    "WALLPAPER",
    "default_gate",
    "family_key",
    "family_of",
]
