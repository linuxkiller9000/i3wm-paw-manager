"""Write the seven shipped looks, so the key set cannot drift between them.

Every look is the same list of keys with different values: that is the promise
that makes switching complete, and hand-writing seven files is how a key ends up
in six of them. The axes are the plan's, the palettes are each project's own.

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
        shadow=18, blur=("dual_kawase", 6), opacity=(0.97, 0.90), backend="glx",
        bar=(34, 12), dunst=(380, 160, 18), font=10,
    ),
    dict(
        id="catppuccin-latte", name="Catppuccin Latte",
        description="Light, rounded, blurred. Catppuccin's light palette.",
        base="#eff1f5", mantle="#e6e9ef", crust="#dce0e8", surface="#ccd0da",
        text="#4c4f69", subtext="#5c5f77", inactive="#9ca0b0",
        accent="#1e66f5", urgent="#d20f39", radius=12, border=2, gaps=(12, 24),
        shadow=16, blur=("dual_kawase", 6), opacity=(0.98, 0.92), backend="glx",
        bar=(34, 12), dunst=(380, 160, 18), font=10,
    ),
    dict(
        id="gruvbox-dark-faded", name="Gruvbox dark, faded accents",
        description="Gruvbox dark with its own faded accents, square corners, no blur.",
        base="#282828", mantle="#1d2021", crust="#141617", surface="#3c3836",
        text="#ebdbb2", subtext="#d5c4a1", inactive="#7c6f64",
        accent="#d79921", urgent="#cc241d", radius=0, border=3, gaps=(8, 16),
        shadow=0, blur=None, opacity=(1.0, 1.0), backend="glx",
        bar=(30, 0), dunst=(420, 170, 20), font=10,
    ),
    dict(
        id="nord", name="Nord",
        description="Cool blue-grey, small radius, light blur.",
        base="#2e3440", mantle="#292e39", crust="#242933", surface="#3b4252",
        text="#d8dee9", subtext="#e5e9f0", inactive="#4c566a",
        accent="#88c0d0", urgent="#bf616a", radius=6, border=2, gaps=(10, 20),
        shadow=12, blur=("dual_kawase", 4), opacity=(0.96, 0.92), backend="glx",
        bar=(32, 6), dunst=(360, 150, 16), font=10,
    ),
    dict(
        id="tokyo-night", name="Tokyo Night",
        description="Deep blue night, rounded, the strongest blur of the seven.",
        base="#1a1b26", mantle="#16161e", crust="#13131a", surface="#292e42",
        text="#c0caf5", subtext="#a9b1d6", inactive="#565f89",
        accent="#7aa2f7", urgent="#f7768e", radius=10, border=2, gaps=(12, 24),
        shadow=20, blur=("dual_kawase", 8), opacity=(0.97, 0.90), backend="glx",
        bar=(34, 10), dunst=(380, 160, 18), font=10,
    ),
    dict(
        id="flat", name="Flat",
        description="No radius, no blur, no shadow, full opacity. Square and quiet.",
        base="#17181a", mantle="#141517", crust="#101112", surface="#1f2124",
        text="#e4e6e8", subtext="#c9ccd0", inactive="#8b9096",
        accent="#3b82f6", urgent="#ef4444", radius=0, border=1, gaps=(0, 0),
        shadow=0, blur=None, opacity=(1.0, 1.0), backend="glx",
        bar=(28, 0), dunst=(320, 120, 12), font=9,
    ),
    dict(
        id="lightweight", name="Lightweight",
        description="Flat's colours with xrender, no blur, no shadows, full opacity.",
        base="#17181a", mantle="#141517", crust="#101112", surface="#1f2124",
        text="#e4e6e8", subtext="#c9ccd0", inactive="#8b9096",
        accent="#3b82f6", urgent="#ef4444", radius=0, border=1, gaps=(6, 12),
        shadow=0, blur=None, opacity=(1.0, 1.0), backend="xrender",
        bar=(28, 0), dunst=(320, 120, 12), font=9,
    ),
]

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
    ("picom", "options", "backend", "{backend}"),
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
]

FONTS = ["i3.title", "i3.bar", "polybar.bar", "dunst.global"]


def values(look: dict) -> dict[str, str]:
    gaps_inner, gaps_outer = look["gaps"]
    bar_height, bar_radius = look["bar"]
    dunst_width, dunst_height, dunst_offset = look["dunst"]
    shadow_on = "true" if look["shadow"] else "false"
    blur_method, blur_strength = look["blur"] or ("dual_kawase", 0)
    return {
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
        "backend": look["backend"], "vsync": "true", "yes": "true",
        "bar_height": str(bar_height), "bar_radius": str(bar_radius),
        "dunst_width": str(dunst_width), "dunst_height": str(dunst_height),
        "dunst_offset": str(dunst_offset),
    }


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
