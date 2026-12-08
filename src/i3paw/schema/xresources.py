"""X resources: the Xft and Xcursor keys, and what xterm and urxvt read.

X resources are one flat namespace of ``name: value`` lines, so a key here is the
resource specifier itself, spelled the way an application looks it up. The
``Xft.*`` and ``Xcursor.*`` keys are read by every Xft application (that is where
hinting, subpixel order, DPI and the cursor size actually live), and the
``XTerm*`` and ``URxvt*`` keys are the two terminals whose appearance is only
configurable this way.

Values and defaults come from the X(7) resource syntax, ``Xft``'s own resource
names (fontconfig: ``Xft.hinting``, ``Xft.hintstyle``, ``Xft.rgba``,
``Xft.lcdfilter``, ``Xft.antialias``, ``Xft.dpi``), ``Xcursor(3)`` for
``Xcursor.size`` and ``Xcursor.theme``, and xterm(1)'s resource list for the
colour and face resources. Where a program treats a value as free text the entry
says so instead of pretending to know the set of answers.
"""

from __future__ import annotations

from .model import COLOR, ENUM, INT, STRING, Group, Setting

RENDERING = "Font rendering"
CURSOR = "Cursors"
XTERM = "xterm"
URXVT = "urxvt"

ON_OFF = ("0", "1")

RENDERING_GROUP = Group(
    RENDERING,
    "What fontconfig does with the fonts, for every Xft application at once. This "
    "is the axis that makes one machine look different from another, and it "
    "depends on no installed family, so a preset may set it freely.",
    (
        Setting("Xft.dpi", "DPI", RENDERING, INT, default="96", minimum=24, maximum=384,
                help="Dots per inch. 96 is the default; a HiDPI screen usually wants 192.",
                doc="Xft.dpi"),
        Setting("Xft.antialias", "Antialiasing", RENDERING, ENUM, values=ON_OFF, default="1",
                help="0 turns antialiasing off entirely.", doc="Xft.antialias"),
        Setting("Xft.hinting", "Hinting", RENDERING, ENUM, values=ON_OFF, default="1",
                help="0 disables hinting.", doc="Xft.hinting"),
        Setting("Xft.hintstyle", "Hint style", RENDERING, ENUM,
                values=("hintslight", "hintmedium", "hintfull", "none"), default="hintslight",
                doc="Xft.hintstyle"),
        Setting("Xft.rgba", "Subpixel order", RENDERING, ENUM,
                values=("rgb", "bgr", "vrgb", "vbgr", "none"), default="rgb",
                help="The order of the subpixels on the panel; 'none' is greyscale.",
                doc="Xft.rgba"),
        Setting("Xft.lcdfilter", "LCD filter", RENDERING, ENUM,
                values=("lcddefault", "lcdlight", "lcdlegacy", "lcdnone"), default="lcddefault",
                doc="Xft.lcdfilter"),
    ),
)

CURSOR_GROUP = Group(
    CURSOR,
    "The cursor theme and its size. Xcursor.theme names a theme that has to be "
    "installed under ~/.icons or an XDG icon directory; the app checks before it "
    "writes, and leaves the setting alone when the theme is not there.",
    (
        Setting("Xcursor.size", "Cursor size", CURSOR, INT, default="24", minimum=8, maximum=128,
                unit=" px", doc="Xcursor.size"),
        Setting("Xcursor.theme", "Cursor theme", CURSOR, STRING, default="",
                help="A directory name under ~/.icons or /usr/share/icons.",
                doc="Xcursor.theme"),
    ),
)

XTERM_GROUP = Group(
    XTERM,
    "xterm reads its colours from resources, so these are the keys that change an "
    "xterm window. Nothing here is reloaded into a window that is already open: a "
    "new xterm is what picks it up.",
    (
        Setting("XTerm*background", "Background", XTERM, COLOR, default="", doc="XTerm*background"),
        Setting("XTerm*foreground", "Foreground", XTERM, COLOR, default="", doc="XTerm*foreground"),
        Setting("XTerm*cursorColor", "Cursor", XTERM, COLOR, default="", doc="XTerm*cursorColor"),
        Setting("XTerm*faceName", "Face name", XTERM, STRING, default="",
                help="A fontconfig family name, for example JetBrains Mono.",
                doc="XTerm*faceName"),
        Setting("XTerm*faceSize", "Face size", XTERM, INT, default="", minimum=4, maximum=72,
                doc="XTerm*faceSize"),
    )
    + tuple(
        Setting(f"XTerm*color{index}", f"Colour {index}", XTERM, COLOR, default="",
                doc=f"XTerm*color{index}")
        for index in range(16)
    ),
)

URXVT_GROUP = Group(
    URXVT,
    "urxvt reads the same resources under its own class. Its font is an X font "
    "specification rather than a family name, so it is written as xft:<family>:size=<n>.",
    (
        Setting("URxvt.background", "Background", URXVT, COLOR, default="", doc="URxvt.background"),
        Setting("URxvt.foreground", "Foreground", URXVT, COLOR, default="", doc="URxvt.foreground"),
        Setting("URxvt.cursorColor", "Cursor", URXVT, COLOR, default="", doc="URxvt.cursorColor"),
        Setting("URxvt.font", "Font", URXVT, STRING, default="",
                pattern=r"^xft:[^:]+(?::(?:size|pixelsize)=\d+(?:\.\d+)?)?$",
                help="An X font specification such as xft:JetBrains Mono:size=11.",
                doc="URxvt.font"),
        Setting("URxvt.internalBorder", "Inner border", URXVT, INT, default="", minimum=0,
                maximum=200, unit=" px", doc="URxvt.internalBorder"),
    )
    + tuple(
        Setting(f"URxvt*color{index}", f"Colour {index}", URXVT, COLOR, default="",
                doc=f"URxvt*color{index}")
        for index in range(16)
    ),
)

GROUPS: tuple[Group, ...] = (RENDERING_GROUP, CURSOR_GROUP, XTERM_GROUP, URXVT_GROUP)

KEYS: tuple[Setting, ...] = tuple(setting for group in GROUPS for setting in group.settings)
BY_KEY: dict[str, Setting] = {setting.name: setting for setting in KEYS}

TERMINAL_GROUPS: tuple[str, ...] = (XTERM, URXVT)


def group_keys(group: str) -> tuple[Setting, ...]:
    for found in GROUPS:
        if found.name == group:
            return found.settings
    return ()


def palette(group: str) -> tuple[Setting, ...]:
    """The sixteen colour rows of xterm or urxvt, in index order."""
    prefix = "XTerm*color" if group == XTERM else "URxvt*color"
    return tuple(
        setting for setting in KEYS if setting.name.startswith(prefix)
    )


def setting_for(name: str) -> Setting | None:
    return BY_KEY.get(name)


__all__ = [
    "BY_KEY",
    "CURSOR_GROUP",
    "GROUPS",
    "KEYS",
    "RENDERING_GROUP",
    "TERMINAL_GROUPS",
    "URXVT_GROUP",
    "XTERM_GROUP",
    "group_keys",
    "palette",
    "setting_for",
]
