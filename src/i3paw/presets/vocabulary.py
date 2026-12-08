"""Which keys a preset may name, and why the rest are out of reach.

There are two different questions and they are answered in two different places:

* does the tool read this key at all? The adapter answers that, by refusing a key
  its schema does not have. A key that does not exist is a broken preset.
* may a *look* touch it? This module answers that. A key can exist, be perfectly
  valid, and still be none of a look's business: what runs at startup, what a
  click does, which screen the bar is on.

The second answer is policy, so it is written once, here, as classes of keys with
the reason each class is out, plus the handful of single keys that need their own
sentence. An adapter does not get to decide that its own `exec` is fine.

A saved setup is not a look: it captures what he already has, so it goes through
the adapter's key list and not through this. Only shipped looks and imported
files are held to it, which is what makes an imported file safe to apply.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .adapter import Change, PresetError


@dataclass(frozen=True)
class Rule:
    pattern: str
    reason: str

    def matches(self, key: str) -> bool:
        return re.fullmatch(self.pattern, key) is not None


# Keys no look may touch, whatever tool they belong to, with the sentence shown
# when a preset tries. The patterns are anchored: a rule matches the whole key.
RULES: tuple[Rule, ...] = (
    Rule(
        r"bindsym|bindcode|bindsym_.+|bindsym-.*",
        "a key binding: a look changes how things look, not what keys do",
    ),
    Rule(
        r"exec|exec_always|script|dmenu|browser",
        "runs a program: a look never changes what runs",
    ),
    Rule(
        r"set|set_from_resource",
        "defines a variable: a look sets values, not names",
    ),
    Rule(
        r"mode|for_window|no_focus|assign|workspace|workspace_layout",
        "window management, not appearance",
    ),
    Rule(
        r"monitor|monitor-fallback|monitor-strict|monitor-exact|output|outputs|"
        r"fake_outputs|force_xinerama|disable_randr15",
        "which screen it is on, which belongs to the machine and not to the look",
    ),
    Rule(
        r"include|include-file|include-directory|inherit|plugins|logpath|log-file|"
        r"write-pid-path|ipc_socket|ipc_kill_timeout|restart_state|socket",
        "names a file or a path: a look never decides what is loaded",
    ),
    Rule(r"enable-ipc|dbus|wm-name|enable-struts|override-redirect|wm-restack",
         "how the tool talks or stacks, not how it looks"),
    Rule(r"tray-.+|click-.+|scroll-.+|double-click-.+|cursor-click|cursor-scroll",
         "what a click does or where the tray sits"),
    Rule(r"font|font-\d+|gtk-font-name|Xft\.font",
         "a font family: a look sets a size through a font slot, and a family only "
         "when it is installed"),
    Rule(r"modules-left|modules-center|modules-right",
         "which modules exist: a look changes how they look, never whether they run"),
    Rule(r"floating_modifier|focus_follows_mouse|mouse_warping|focus_wrapping|"
         r"force_focus_wrapping|focus_on_window_activation",
         "how focus moves, which is how he works rather than how it looks"),
    Rule(r"ipc|ipc-.*", "IPC, not appearance"),
    Rule(
        r"icon_path|icon-theme|icon_theme|icon_paths",
        "a theme or a path: a look names it as an asset, and the app checks it is installed",
    ),
)

# What a section may be, per tool. A look addresses a section when the key lives
# in one; a section that is not here is out of reach.
SECTIONS: dict[str, str] = {
    "i3": r"|bar|bar/\d+|colours",
    "polybar": r"bar/.*|module/.*",
    "picom": r"options",
    "dunst": r"global|urgency_low|urgency_normal|urgency_critical",
}

SECTION_REASONS: dict[str, str] = {
    "dunst": "a rule decides what notifies and how, which is behaviour rather than a look",
    "picom": "a wintype or a rule block is per-window behaviour, not a look",
}


def section_reason(tool: str, section: str | None) -> str | None:
    """Why a look may not write in this section, or None."""
    if not section:
        return None
    allowed = SECTIONS.get(tool)
    if allowed is None:
        return None
    if re.fullmatch(allowed, section):
        return None
    if tool == "dunst":
        return SECTION_REASONS["dunst"]
    if tool == "picom":
        return SECTION_REASONS["picom"]
    if tool == "i3" and section.startswith("mode"):
        return "a mode block: a look does not change his modes"
    return f"[{section}] is not a section a look may write in"


def reason(tool: str, key: str, section: str | None = None) -> str | None:
    """Why a look may not set this key, or None when it may."""
    from_section = section_reason(tool, section)
    if from_section:
        return from_section
    for rule in RULES:
        if rule.matches(key):
            return rule.reason
    return None


def check(change: Change) -> None:
    """Refuse a change a look may not make, naming the entry and the reason."""
    why = reason(change.tool, change.key, change.section)
    if why:
        raise PresetError(f"{change.where()}: {why}")


def check_all(changes) -> None:
    for change in changes:
        check(change)
