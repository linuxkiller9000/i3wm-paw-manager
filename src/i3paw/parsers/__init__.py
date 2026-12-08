"""Parsers for the four config dialects.

Each module exposes ``parse(text)`` returning a document whose ``render()``
reproduces the input byte for byte.
"""

<<<<<<< HEAD
from . import dunst, i3, picom, polybar, toml, xresources  # noqa: F401
=======
from . import dunst, i3, picom, polybar, rasi  # noqa: F401
>>>>>>> rasi: a parser for rofi's theme language that keeps every byte

PARSERS = {
    "i3": i3.parse,
    "picom": picom.parse,
    "polybar": polybar.parse,
    "dunst": dunst.parse,
<<<<<<< HEAD
    "alacritty": toml.parse,
    "xresources": xresources.parse,
=======
    "rofi": rasi.parse,
>>>>>>> rasi: a parser for rofi's theme language that keeps every byte
}


def parse(tool: str, text: str):
    try:
        return PARSERS[tool](text)
    except KeyError:
        raise ValueError(f"no parser for {tool!r}") from None
