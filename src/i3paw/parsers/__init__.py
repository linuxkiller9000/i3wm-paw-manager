"""Parsers for the four config dialects.

Each module exposes ``parse(text)`` returning a document whose ``render()``
reproduces the input byte for byte.
"""

from . import dunst, i3, picom, polybar, rasi, toml, xresources  # noqa: F401

PARSERS = {
    "i3": i3.parse,
    "picom": picom.parse,
    "polybar": polybar.parse,
    "dunst": dunst.parse,
    "rofi": rasi.parse,
    "alacritty": toml.parse,
    "xresources": xresources.parse,
}


def parse(tool: str, text: str):
    try:
        return PARSERS[tool](text)
    except KeyError:
        raise ValueError(f"no parser for {tool!r}") from None
