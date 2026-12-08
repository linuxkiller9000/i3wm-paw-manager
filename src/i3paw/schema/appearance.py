"""The keys the appearance channels really hold, as data.

Two files, two sets of keys, and one rule for both: only what can be written
honestly is here. The GTK keys are the ones ``GtkSettings`` reads out of
``~/.config/gtk-3.0/settings.ini``; the wallpaper keys are this app's own record
of what it set, because the wallpaper itself lives in an X property and not in
any config file.

What is deliberately missing from the GTK list, and why:

* a monospace font key. GTK3 has none. ``gtk-font-name`` is the interface font;
  the monospace family reaches GTK through gsettings
  (``org.gnome.desktop.interface monospace-font-name``) or fontconfig, neither of
  which this app writes. Writing a made-up key here would be a line nothing
  reads, so the page says so instead.
* ``gtk-color-scheme``. Deprecated in GTK 3.20 and ignored since; colours reach
  GTK through the theme and through user CSS, which is a separate channel.
* ``gtk-modules``. It loads code into every GTK process; a look has no business
  there.
"""

from __future__ import annotations

from .model import BOOL, COLOR, ENUM, FONT, INT, PATH, STRING, Setting

GTK_GROUP = "Settings"
WALLPAPER_GROUP = "Wallpaper"

THEME_NOTE = (
    "A libadwaita application draws its own theme and ignores this name; it does "
    "honour the dark preference and, through user CSS, the colours."
)

GTK_SETTINGS: tuple[Setting, ...] = (
    Setting(
        name="gtk-theme-name",
        label="GTK theme",
        group=GTK_GROUP,
        kind=STRING,
        help="The name of a theme directory under ~/.themes or /usr/share/themes.",
        note=THEME_NOTE,
    ),
    Setting(
        name="gtk-icon-theme-name",
        label="Icon theme",
        group=GTK_GROUP,
        kind=STRING,
        help="The name of an icon theme directory that holds an index.theme.",
        note="Read by an application when it starts, so a running window keeps its old icons.",
    ),
    Setting(
        name="gtk-cursor-theme-name",
        label="Cursor theme",
        group=GTK_GROUP,
        kind=STRING,
        help="The name of a cursor theme directory that holds a cursors directory.",
        note=(
            "Only applications started afterwards pick it up, and the root window "
            "keeps the cursor it already has."
        ),
    ),
    Setting(
        name="gtk-cursor-theme-size",
        label="Cursor size",
        group=GTK_GROUP,
        kind=INT,
        default="0",
        minimum=0,
        maximum=512,
        help="In pixels. 0 lets the theme decide.",
    ),
    Setting(
        name="gtk-font-name",
        label="Interface font",
        group=GTK_GROUP,
        kind=FONT,
        help='Family and size, as GTK writes it: "Inter 10".',
        note="The family is written only when fontconfig resolves it; otherwise the size alone cannot be set here.",
    ),
    Setting(
        name="gtk-application-prefer-dark-theme",
        label="Prefer the dark variant",
        group=GTK_GROUP,
        kind=BOOL,
        default="false",
        help="Asks the theme for its dark variant. This one reaches libadwaita applications too.",
    ),
    Setting(
        name="gtk-enable-animations",
        label="Animations",
        group=GTK_GROUP,
        kind=BOOL,
        default="true",
    ),
    Setting(
        name="gtk-decoration-layout",
        label="Titlebar buttons",
        group=GTK_GROUP,
        kind=STRING,
        pattern=r"^[a-z,:]+$",
        help='Where the buttons sit, for example "menu:minimize,maximize,close".',
        note=(
            "This changes what a window control does, not only how it looks, so a "
            "shipped look leaves it alone unless you ask for it."
        ),
    ),
    Setting(
        name="gtk-dialogs-use-header",
        label="Header bars in dialogs",
        group=GTK_GROUP,
        kind=BOOL,
        default="true",
    ),
)

GTK_BY_KEY: dict[str, Setting] = {setting.name: setting for setting in GTK_SETTINGS}

# GTK writes these as GLib key-file booleans, which are true/false rather than
# the yes/no the i3 schema uses.
GTK_BOOLEANS = tuple(setting.name for setting in GTK_SETTINGS if setting.kind == BOOL)

SETTERS = ("feh", "xwallpaper", "hsetroot")

MODES = ("fill", "scale", "max", "tile", "center")

MODE_LABELS = {
    "fill": "Fill the screen, cropping what does not fit",
    "scale": "Stretch to the screen, ignoring the aspect ratio",
    "max": "Fit the whole image, with bars where it does not fill",
    "tile": "Repeat the image from the top left",
    "center": "Centre the image at its own size",
}

WALLPAPER_SETTINGS: tuple[Setting, ...] = (
    Setting(
        name="setter",
        label="Wallpaper setter",
        group=WALLPAPER_GROUP,
        kind=ENUM,
        values=SETTERS,
        help="The program that puts the image on the root window.",
        note="Only a setter that is installed can be used, and this app never installs one.",
    ),
    Setting(
        name="mode",
        label="Mode",
        group=WALLPAPER_GROUP,
        kind=ENUM,
        values=MODES,
        default="fill",
    ),
    Setting(
        name="image",
        label="Image",
        group=WALLPAPER_GROUP,
        kind=PATH,
        help="A PNG, JPEG, GIF, BMP or TIFF that exists on this machine.",
    ),
    Setting(
        name="colour",
        label="Or a flat colour",
        group=WALLPAPER_GROUP,
        kind=COLOR,
        help="Written instead of the image when it is set. Needs hsetroot.",
    ),
)

WALLPAPER_BY_KEY: dict[str, Setting] = {setting.name: setting for setting in WALLPAPER_SETTINGS}

OUTPUT_SETTINGS: tuple[Setting, ...] = (
    Setting(
        name="image",
        label="Image",
        group=WALLPAPER_GROUP,
        kind=PATH,
    ),
    Setting(
        name="mode",
        label="Mode",
        group=WALLPAPER_GROUP,
        kind=ENUM,
        values=MODES,
        default="fill",
    ),
)

OUTPUT_BY_KEY: dict[str, Setting] = {setting.name: setting for setting in OUTPUT_SETTINGS}

__all__ = [
    "GTK_BOOLEANS",
    "GTK_BY_KEY",
    "GTK_GROUP",
    "GTK_SETTINGS",
    "MODE_LABELS",
    "MODES",
    "OUTPUT_BY_KEY",
    "OUTPUT_SETTINGS",
    "SETTERS",
    "WALLPAPER_BY_KEY",
    "WALLPAPER_GROUP",
    "WALLPAPER_SETTINGS",
]
