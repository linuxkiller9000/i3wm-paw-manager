"""The component vocabulary every adapter shares.

A component is the thing a person sees, not the file it lives in: the bar is
polybar, the compositor is picom, the launcher is rofi. Adapters declare which
components they serve, and a preset is filtered by component before anything is
planned, so "apply only the bar" and "leave GTK alone" are filters on this list
rather than special cases inside the engine.

Adding a component is a line here and an adapter that serves it. Nothing else
in the engine knows the names.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Component:
    """One part of the desktop a preset can touch."""

    id: str
    label: str
    note: str = ""


COMPONENTS: tuple[Component, ...] = (
    Component("i3", "The window manager", "gaps, borders, colours, fonts of the frame"),
    Component("picom", "The compositor", "shadows, blur, opacity, corners"),
    Component("polybar", "The bar", "geometry, colours, fonts, modules' appearance"),
    Component(
        "dunst",
        "Notifications",
        "the notification window and its rules, where a rule with no filter matches "
        "every notification",
    ),
    Component("rofi", "The launcher", "the launcher's window, colours and font"),
    Component("terminal", "The terminal", "colours and font of the terminal he runs"),
    Component("gtk", "GTK applications", "the GTK theme and its settings"),
    Component("icons", "Icon themes", "the icon theme in use"),
    Component("cursors", "Cursor themes", "the cursor theme and its size"),
    Component("wallpaper", "The wallpaper", "the image behind the windows"),
    Component("fonts", "Fonts", "the families and sizes other components use"),
)

BY_ID: dict[str, Component] = {component.id: component for component in COMPONENTS}

ORDER: tuple[str, ...] = tuple(component.id for component in COMPONENTS)


def known(component_id: str) -> bool:
    return component_id in BY_ID


def label(component_id: str) -> str:
    """The name to show for a component, or the id itself if it is unknown."""
    found = BY_ID.get(component_id)
    return found.label if found else component_id


def names(component_ids) -> str:
    """A list of components in the order above, as one readable phrase."""
    wanted = [name for name in ORDER if name in set(component_ids)]
    if not wanted:
        return "nothing"
    labels = []
    for index, name in enumerate(wanted):
        text = label(name)
        # only the first keeps its capital: "The window manager and the bar"
        if index and text.startswith("The "):
            text = "the " + text[4:]
        labels.append(text)
    if len(labels) == 1:
        return labels[0]
    return ", ".join(labels[:-1]) + " and " + labels[-1]
