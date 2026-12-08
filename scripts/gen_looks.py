"""Write the seven shipped looks, so the key set cannot drift between them.

Every look is the same list of keys with different values: that is the promise
that makes switching complete, and hand-writing seven files is how a key ends up
in six of them. The axes are the plan's, the palettes are each project's own.

A look spans the components a person sees: the window manager, the compositor,
the bar, notifications, the launcher, the terminal, GTK's own settings, the icon
and cursor themes, and the font slots. It names themes, never paths, so nothing
in the shipped data belongs to one machine. It names no wallpaper: see
``docs/presets.md`` for why.

Run from the repository root:  python scripts/gen_looks.py
"""

from __future__ import annotations

import json
from pathlib import Path

LOOKS = [
    # id, name, palette, and the axes that actually change between looks
    dict(
        id="catppuccin-mocha", name="Catppuccin Mocha",
        description="Dark, rounded, blurred, soft shadows. Catppuccin's own palette.",
        base="#1e1e2e", mantle="#181825", crust="#11111b", surface="#313244",
        text="#cdd6f4", subtext="#a6adc8", inactive="#6c7086",
        accent="#89b4fa", urgent="#f38ba8", radius=12, border=2, gaps=(12, 24),
        shadow=18, blur=("dual_kawase", 6), opacity=(0.97, 0.90),
        bar=(34, 12), dunst=(380, 160, 18), font=10,
        rofi=(42, 10),
        gtk=dict(theme="Catppuccin-Mocha", dark=True, icons="Papirus-Dark",
                 cursor="Bibata-Modern-Ice", cursor_size=24),
        term=("#1e1e2e", "#cdd6f4",
              "#45475a", "#f38ba8", "#a6e3a1", "#f9e2af",
              "#89b4fa", "#f5c2e7", "#94e2d5", "#bac2de",
              "#585b70", "#f38ba8", "#a6e3a1", "#f9e2af",
              "#89b4fa", "#f5c2e7", "#94e2d5", "#a6adc8"),
    ),
    dict(
        id="catppuccin-latte", name="Catppuccin Latte",
        description="Light, rounded, blurred. Catppuccin's light palette.",
        base="#eff1f5", mantle="#e6e9ef", crust="#dce0e8", surface="#ccd0da",
        text="#4c4f69", subtext="#5c5f77", inactive="#9ca0b0",
        accent="#1e66f5", urgent="#d20f39", radius=12, border=2, gaps=(12, 24),
        shadow=16, blur=("dual_kawase", 6), opacity=(0.98, 0.92),
        bar=(34, 12), dunst=(380, 160, 18), font=10,
        rofi=(42, 10),
        gtk=dict(theme="Catppuccin-Latte", dark=False, icons="Papirus-Light",
                 cursor="Bibata-Modern-Ice", cursor_size=24),
        term=("#eff1f5", "#4c4f69",
              "#5c5f77", "#d20f39", "#40a02b", "#df8e1d",
              "#1e66f5", "#ea76cb", "#179299", "#acb0be",
              "#6c6f85", "#d20f39", "#40a02b", "#df8e1d",
              "#1e66f5", "#ea76cb", "#179299", "#bcc0cc"),
    ),
    dict(
        id="gruvbox-dark-faded", name="Gruvbox dark, faded accents",
        description="Gruvbox dark with its own faded accents, square corners, no blur.",
        base="#282828", mantle="#1d2021", crust="#141617", surface="#3c3836",
        text="#ebdbb2", subtext="#d5c4a1", inactive="#7c6f64",
        accent="#d79921", urgent="#cc241d", radius=0, border=3, gaps=(8, 16),
        shadow=0, blur=None, opacity=(1.0, 1.0),
        bar=(30, 0), dunst=(420, 170, 20), font=10,
        rofi=(44, 9),
        gtk=dict(theme="Gruvbox-Dark", dark=True, icons="Papirus-Dark",
                 cursor="Bibata-Modern-Classic", cursor_size=24),
        term=("#282828", "#ebdbb2",
              "#282828", "#cc241d", "#98971a", "#d79921",
              "#458588", "#b16286", "#689d6a", "#a89984",
              "#928374", "#fb4934", "#b8bb26", "#fabd2f",
              "#83a598", "#d3869b", "#8ec07c", "#ebdbb2"),
    ),
    dict(
        id="nord", name="Nord",
        description="Cool blue-grey, small radius, light blur.",
        base="#2e3440", mantle="#292e39", crust="#242933", surface="#3b4252",
        text="#d8dee9", subtext="#e5e9f0", inactive="#4c566a",
        accent="#88c0d0", urgent="#bf616a", radius=6, border=2, gaps=(10, 20),
        shadow=12, blur=("dual_kawase", 4), opacity=(0.96, 0.92),
        bar=(32, 6), dunst=(360, 150, 16), font=10,
        rofi=(40, 10),
        gtk=dict(theme="Nordic", dark=True, icons="Papirus-Dark",
                 cursor="Bibata-Modern-Ice", cursor_size=24),
        term=("#2e3440", "#d8dee9",
              "#3b4252", "#bf616a", "#a3be8c", "#ebcb8b",
              "#81a1c1", "#b48ead", "#88c0d0", "#e5e9f0",
              "#4c566a", "#bf616a", "#a3be8c", "#ebcb8b",
              "#81a1c1", "#b48ead", "#8fbcbb", "#eceff4"),
    ),
    dict(
        id="tokyo-night", name="Tokyo Night",
        description="Deep blue night, rounded, the strongest blur of the seven.",
        base="#1a1b26", mantle="#16161e", crust="#13131a", surface="#292e42",
        text="#c0caf5", subtext="#a9b1d6", inactive="#565f89",
        accent="#7aa2f7", urgent="#f7768e", radius=10, border=2, gaps=(12, 24),
        shadow=20, blur=("dual_kawase", 8), opacity=(0.97, 0.90),
        bar=(34, 10), dunst=(380, 160, 18), font=10,
        rofi=(42, 10),
        gtk=dict(theme="Tokyonight-Dark", dark=True, icons="Papirus-Dark",
                 cursor="Bibata-Modern-Ice", cursor_size=24),
        term=("#1a1b26", "#c0caf5",
              "#15161e", "#f7768e", "#9ece6a", "#e0af68",
              "#7aa2f7", "#bb9af7", "#7dcfff", "#a9b1d6",
              "#414868", "#f7768e", "#9ece6a", "#e0af68",
              "#7aa2f7", "#bb9af7", "#7dcfff", "#c0caf5"),
    ),
    dict(
        id="flat", name="Flat",
        description="No radius, no blur, no shadow, full opacity. Square and quiet.",
        base="#17181a", mantle="#141517", crust="#101112", surface="#1f2124",
        text="#e4e6e8", subtext="#c9ccd0", inactive="#8b9096",
        accent="#3b82f6", urgent="#ef4444", radius=0, border=1, gaps=(0, 0),
        shadow=0, blur=None, opacity=(1.0, 1.0),
        bar=(28, 0), dunst=(320, 120, 12), font=9,
        rofi=(38, 10),
        gtk=dict(theme="Adwaita", dark=True, icons="Adwaita",
                 cursor="Adwaita", cursor_size=24),
        term=("#17181a", "#e4e6e8",
              "#101112", "#ef4444", "#22c55e", "#eab308",
              "#3b82f6", "#a855f7", "#06b6d4", "#c9ccd0",
              "#4b5058", "#f87171", "#4ade80", "#facc15",
              "#60a5fa", "#c084fc", "#22d3ee", "#e4e6e8"),
    ),
    dict(
        id="lightweight", name="Lightweight",
        description="Flat's colours with xrender, no blur, no shadows, full opacity.",
        base="#17181a", mantle="#141517", crust="#101112", surface="#1f2124",
        text="#e4e6e8", subtext="#c9ccd0", inactive="#8b9096",
        accent="#3b82f6", urgent="#ef4444", radius=0, border=1, gaps=(6, 12),
        shadow=0, blur=None, opacity=(1.0, 1.0),
        bar=(28, 0), dunst=(320, 120, 12), font=9,
        rofi=(38, 10),
        gtk=dict(theme="Adwaita", dark=True, icons="Adwaita",
                 cursor="Adwaita", cursor_size=24),
        term=("#17181a", "#e4e6e8",
              "#101112", "#ef4444", "#22c55e", "#eab308",
              "#3b82f6", "#a855f7", "#06b6d4", "#c9ccd0",
              "#4b5058", "#f87171", "#4ade80", "#facc15",
              "#60a5fa", "#c084fc", "#22d3ee", "#e4e6e8"),
    ),
]

# The sixteen palette names, in the order alacritty and every terminal writes
# them: the eight normal colours, then the eight bright ones.
TERM_NAMES = (
    "black", "red", "green", "yellow", "blue", "magenta", "cyan", "white",
    "bright.black", "bright.red", "bright.green", "bright.yellow",
    "bright.blue", "bright.magenta", "bright.cyan", "bright.white",
)

SETS = [
    # i3: the six client classes and the four gaps-adjacent directives
    ("i3", None, "client.background", "{base}"),
    ("i3", None, "client.focused", "{accent} {accent} {base} {accent} {accent}"),
    ("i3", None, "client.focused_inactive", "{surface} {surface} {text} {surface} {surface}"),
    ("i3", None, "client.unfocused", "{mantle} {mantle} {subtext} {mantle} {mantle}"),
    ("i3", None, "client.urgent", "{urgent} {urgent} {base} {urgent} {urgent}"),
    ("i3", None, "client.placeholder", "{base} {base} {text} {base} {base}"),
    ("i3", None, "gaps:inner", "{gaps_inner}"),
    ("i3", None, "gaps:outer", "{gaps_outer}"),
    # i3bar's own block
    ("i3", None, "bar.height", "{bar_height}"),
    ("i3", None, "background", "{base}"),
    ("i3", None, "statusline", "{text}"),
    ("i3", None, "separator", "{surface}"),
    ("i3", None, "focused_workspace", "{accent} {base} {accent}"),
    ("i3", None, "active_workspace", "{surface} {text} {surface}"),
    ("i3", None, "inactive_workspace", "{base} {inactive} {base}"),
    ("i3", None, "urgent_workspace", "{urgent} {base} {urgent}"),
    # picom
    ("picom", "options", "vsync", "{vsync}"),
    ("picom", "options", "use-damage", "{yes}"),
    ("picom", "options", "corner-radius", "{radius}"),
    ("picom", "options", "shadow", "{shadow_on}"),
    ("picom", "options", "shadow-radius", "{shadow}"),
    ("picom", "options", "shadow-offset-x", "{shadow_offset}"),
    ("picom", "options", "shadow-offset-y", "{shadow_offset}"),
    ("picom", "options", "shadow-opacity", "{shadow_opacity}"),
    ("picom", "options", "shadow-color", "{crust}"),
    ("picom", "options", "active-opacity", "{opacity_active}"),
    ("picom", "options", "inactive-opacity", "{opacity_inactive}"),
    ("picom", "options", "blur-background", "{blur_on}"),
    ("picom", "options", "blur-method", "{blur_method}"),
    ("picom", "options", "blur-strength", "{blur_strength}"),
    # polybar, bar/main
    ("polybar", "bar/main", "height", "{bar_height}"),
    ("polybar", "bar/main", "radius", "{bar_radius}"),
    ("polybar", "bar/main", "background", "{base}"),
    ("polybar", "bar/main", "foreground", "{text}"),
    ("polybar", "bar/main", "line-size", "{border}"),
    ("polybar", "bar/main", "line-color", "{surface}"),
    ("polybar", "bar/main", "padding-left", "4"),
    ("polybar", "bar/main", "padding-right", "4"),
    ("polybar", "bar/main", "module-margin-left", "1"),
    ("polybar", "bar/main", "module-margin-right", "1"),
    # dunst
    ("dunst", "global", "width", "{dunst_width}"),
    ("dunst", "global", "height", "{dunst_height}"),
    ("dunst", "global", "origin", "top-right"),
    ("dunst", "global", "offset", "({dunst_offset}, {dunst_offset})"),
    ("dunst", "global", "frame_width", "{border}"),
    ("dunst", "global", "text_icon_padding", "10"),
    ("dunst", "global", "corner_radius", "{radius}"),
    ("dunst", "global", "padding", "14"),
    ("dunst", "global", "separator_color", "frame"),
    ("dunst", "global", "transparency", "0"),
    ("dunst", "urgency_low", "background", "{mantle}"),
    ("dunst", "urgency_low", "foreground", "{subtext}"),
    ("dunst", "urgency_low", "frame_color", "{surface}"),
    ("dunst", "urgency_low", "timeout", "6"),
    ("dunst", "urgency_normal", "background", "{base}"),
    ("dunst", "urgency_normal", "foreground", "{text}"),
    ("dunst", "urgency_normal", "frame_color", "{accent}"),
    ("dunst", "urgency_normal", "timeout", "10"),
    ("dunst", "urgency_critical", "background", "{base}"),
    ("dunst", "urgency_critical", "foreground", "{urgent}"),
    ("dunst", "urgency_critical", "frame_color", "{urgent}"),
    ("dunst", "urgency_critical", "timeout", "0"),
    # rofi: the launcher's window, its list and its two states. Colours and
    # dimensions only, and never the @theme line: the theme it names is his.
    ("rofi", "window", "width", "{rofi_width}em"),
    ("rofi", "window", "background-color", "{base}"),
    ("rofi", "window", "border-color", "{surface}"),
    ("rofi", "window", "border", "{border}px"),
    ("rofi", "window", "border-radius", "{radius}px"),
    ("rofi", "window", "padding", "{rofi_padding}px"),
    ("rofi", "window", "transparency", "real"),
    ("rofi", "mainbox", "spacing", "8px"),
    ("rofi", "mainbox", "background-color", "{mantle}"),
    ("rofi", "inputbar", "background-color", "{surface}"),
    ("rofi", "inputbar", "padding", "6px"),
    ("rofi", "inputbar", "border-radius", "{rofi_radius}px"),
    ("rofi", "entry", "text-color", "{text}"),
    ("rofi", "entry", "cursor-color", "{accent}"),
    ("rofi", "prompt", "text-color", "{subtext}"),
    ("rofi", "listview", "lines", "{rofi_lines}"),
    ("rofi", "listview", "background-color", "{mantle}"),
    ("rofi", "listview", "border-radius", "{rofi_radius}px"),
    ("rofi", "element", "background-color", "{base}"),
    ("rofi", "element", "text-color", "{text}"),
    ("rofi", "element", "padding", "6px"),
    ("rofi", "element-text", "text-color", "{text}"),
    ("rofi", "element-text", "highlight", "bold"),
    ("rofi", "element-icon", "size", "20px"),
    ("rofi", "scrollbar", "handle-color", "{accent}"),
    ("rofi", "scrollbar", "handle-width", "4px"),
    ("rofi", "button", "text-color", "{accent}"),
    # GTK: the settings xsettingsd and settings.ini carry. The theme, icon and
    # cursor names are assets below, not keys, so they are checked installed.
    ("gtk", "Settings", "gtk-application-prefer-dark-theme", "{gtk_dark}"),
    ("gtk", "Settings", "gtk-enable-animations", "{gtk_animations}"),
    ("gtk", "Settings", "gtk-decoration-layout", "{gtk_decorations}"),
    ("gtk", "Settings", "gtk-dialogs-use-header", "{gtk_headers}"),
    ("gtk", "Settings", "gtk-cursor-theme-size", "{gtk_cursor_size}"),
    # the terminal's palette: the foreground, the background, and the sixteen
    # colours a program can ask for. This is most of what makes one look read
    # differently from another in a terminal.
    ("terminal", None, "colors.primary.background", "{base}"),
    ("terminal", None, "colors.primary.foreground", "{text}"),
]

for _name in TERM_NAMES:
    # the eight normal colours live under colors.normal, the bright ones under
    # colors.bright: the names above are the palette's, not alacritty's paths
    _key = f"colors.{_name}" if _name.startswith("bright.") else f"colors.normal.{_name}"
    SETS.append(("terminal", None, _key, "{term_" + _name.replace(".", "_") + "}"))

ASSETS = [
    ("gtk-theme", "theme"),
    ("icon-theme", "icons"),
    ("cursor-theme", "cursor"),
]

#: The font slots a look fills. GTK3 has one font key and no monospace one, and
#: alacritty keeps a family and a size in two keys where a slot carries one, so
#: those two are not here yet rather than half-written.
FONTS = ["i3.title", "i3.bar", "polybar.bar", "dunst.global",
         "rofi.window", "gtk.ui"]


def values(look: dict) -> dict[str, str]:
    gaps_inner, gaps_outer = look["gaps"]
    bar_height, bar_radius = look["bar"]
    dunst_width, dunst_height, dunst_offset = look["dunst"]
    rofi_width, rofi_lines = look["rofi"]
    shadow_on = "true" if look["shadow"] else "false"
    blur_method, blur_strength = look["blur"] or ("dual_kawase", 0)
    gtk = look["gtk"]
    filled = {
        "base": look["base"], "mantle": look["mantle"], "crust": look["crust"],
        "surface": look["surface"], "text": look["text"], "subtext": look["subtext"],
        "inactive": look["inactive"], "accent": look["accent"], "urgent": look["urgent"],
        "radius": str(look["radius"]), "border": str(look["border"]),
        "gaps_inner": str(gaps_inner), "gaps_outer": str(gaps_outer),
        "shadow": str(look["shadow"]),
        "shadow_offset": str(-look["shadow"] // 2 if look["shadow"] else 0),
        "shadow_opacity": "0.35" if look["shadow"] else "0.0",
        "shadow_on": shadow_on,
        "blur_on": "true" if look["blur"] else "false",
        "blur_method": blur_method, "blur_strength": str(blur_strength),
        "opacity_active": f"{look['opacity'][0]:.2f}",
        "opacity_inactive": f"{look['opacity'][1]:.2f}",
        "vsync": "true", "yes": "true",
        "bar_height": str(bar_height), "bar_radius": str(bar_radius),
        "dunst_width": str(dunst_width), "dunst_height": str(dunst_height),
        "dunst_offset": str(dunst_offset),
        "rofi_width": str(rofi_width), "rofi_lines": str(rofi_lines),
        "rofi_padding": str(max(6, look["radius"] + 4)),
        "rofi_radius": str(max(0, look["radius"] - 2)),
        "gtk_dark": "true" if gtk["dark"] else "false",
        "gtk_animations": "true" if gtk.get("animations", False) else "false",
        "gtk_decorations": gtk.get("decorations", ":minimize,maximize,close"),
        "gtk_headers": "true" if gtk.get("headers", True) else "false",
        "gtk_cursor_size": str(gtk["cursor_size"]),
    }
    # the first two entries are the background and the foreground, which the
    # primary keys above already carry; the sixteen after them are the palette
    for name, colour in zip(TERM_NAMES, look["term"][2:]):
        filled["term_" + name.replace(".", "_")] = colour
    return filled


def quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def document(look: dict) -> str:
    filled = values(look)
    lines = ["[preset]"]
    lines.append(f"id = {quote(look['id'])}")
    lines.append(f"name = {quote(look['name'])}")
    lines.append("version = 1")
    lines.append(f"description = {quote(look['description'])}")
    for tool, section, key, template in SETS:
        lines.append("")
        lines.append("[[set]]")
        lines.append(f"tool = {quote(tool)}")
        if section:
            lines.append(f"section = {quote(section)}")
        lines.append(f"key = {quote(key)}")
        lines.append(f"value = {quote(template.format(**filled))}")
    for target in FONTS:
        lines.append("")
        lines.append("[[font]]")
        lines.append(f"target = {quote(target)}")
        lines.append(f"size = {look['font']}")
    for kind, field in ASSETS:
        lines.append("")
        lines.append("[[asset]]")
        lines.append(f"kind = {quote(kind)}")
        lines.append(f"name = {quote(look['gtk'][field])}")
        lines.append('on_missing = "skip"')
    return "\n".join(lines) + "\n"


def main() -> None:
    folder = Path("src/i3paw/presets/looks")
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for look in LOOKS:
        path = folder / f"{look['id']}.toml"
        path.write_text(document(look), encoding="utf-8")
        written.append(str(path))
    print(json.dumps({"written": written}, indent=2))


if __name__ == "__main__":
    main()
