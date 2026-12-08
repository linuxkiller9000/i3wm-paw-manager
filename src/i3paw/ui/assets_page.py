"""The assets page: what this machine has, before a look asks for it.

Nothing on this page writes anything. It is the answer to "would this look work
here", in the four kinds of thing a look names and this app cannot install: a
font family, an icon theme, a cursor theme and a wallpaper. Every line comes from
the shared asset gate, so it is the same check a preset goes through, and the
same sentence a skipped setting shows in the diff.

The families checked first are the two the app was told to use: Inter for the
interface and JetBrains Mono for monospace. Anything else named in the GTK file
is added, because a family that is already in a config is the one that matters
most when it turns out not to be installed.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..assets import CURSOR, FONT, ICON, WALLPAPER
from ..schema import appearance as schema
from ..tools import wallpaper as wallpaper_tools

#: The families the app was asked to use, from docs/scope.md.
NAMED_FAMILIES = ("Inter", "JetBrains Mono")


class AssetsPage(QWidget):
    """A read-only report of what is installed, grouped by kind."""

    edited = Signal()

    def __init__(self, gate, parent: QWidget | None = None, *, gtk=None, wallpaper=None) -> None:
        super().__init__(parent)
        self.gate = gate
        self.gtk = gtk
        self.wallpaper = wallpaper

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 12, 18, 12)
        outer.setSpacing(10)

        title = QLabel("Assets")
        title.setObjectName("sectionTitle")
        outer.addWidget(title)

        self.blurb = QLabel(
            "Fonts, icon themes, cursor themes and wallpapers are checked, never installed: a "
            "name that is not here is reported and the setting that named it is left alone. "
            "The check is offline."
        )
        self.blurb.setObjectName("pageBlurb")
        self.blurb.setWordWrap(True)
        outer.addWidget(self.blurb)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.body = QWidget()
        self.column = QVBoxLayout(self.body)
        self.column.setContentsMargins(0, 0, 8, 0)
        self.column.setSpacing(0)
        self.scroll.setWidget(self.body)
        outer.addWidget(self.scroll, 1)

        row = QVBoxLayout()
        self.refresh_button = QPushButton("Check again")
        self.refresh_button.setObjectName("primaryButton")
        self.refresh_button.clicked.connect(self.reload)
        row.addWidget(self.refresh_button)
        outer.addLayout(row)

        self.reload()

    # -- loading ----------------------------------------------------------
    def reload(self) -> None:
        while self.column.count():
            item = self.column.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._fonts()
        self._themes()
        self._wallpaper()
        self._xsettings()
        self.column.addStretch(1)

    def _heading(self, text: str, blurb: str = "") -> None:
        heading = QLabel(text)
        heading.setObjectName("sectionTitle")
        self.column.addWidget(heading)
        if blurb:
            note = QLabel(blurb)
            note.setObjectName("pageBlurb")
            note.setWordWrap(True)
            self.column.addWidget(note)

    def _line(self, text: str) -> None:
        label = QLabel(text)
        label.setObjectName("pageBlurb")
        label.setWordWrap(True)
        self.column.addWidget(label)

    def _fonts(self) -> None:
        self._heading(
            "Fonts",
            "A family is installed when fontconfig resolves the name to itself. fc-match never "
            "fails: asked for a family that is not installed it answers the best substitute it "
            "has, so the resolved family is compared with the one that was asked for.",
        )
        families = list(NAMED_FAMILIES)
        if self.gtk is not None:
            named = self.gtk.raw("gtk-font-name") or ""
            if named:
                from ..assets import family_of

                family, _size = family_of(named)
                if family and family not in families:
                    families.append(family)
        for family in families:
            asset = self.gate.font(family)
            self._line(self._status(asset))

    def _themes(self) -> None:
        icons = self.gate.icon_themes()
        cursors = self.gate.cursor_themes()
        self._heading(
            "Icon and cursor themes",
            "An icon theme is a directory with an index.theme; a cursor theme is a directory "
            "with files under cursors. That is the same fact the toolkit checks, and it costs "
            "one directory listing.",
        )
        self._line(f"icon themes ({len(icons)}): " + (", ".join(icons) or "none found"))
        self._line(f"cursor themes ({len(cursors)}): " + (", ".join(cursors) or "none found"))
        if self.gtk is not None:
            gtk_themes = self.gtk.gtk_themes()
            self._heading(
                "GTK themes",
                "A GTK3 theme needs a gtk-3.0/gtk.css inside its directory. A theme with only "
                "gtk-2.0 in it does not change a GTK3 application.",
            )
            self._line(f"({len(gtk_themes)}): " + (", ".join(gtk_themes) or "none found"))

    def _wallpaper(self) -> None:
        self._heading(
            "Wallpaper setters",
            "Only a setter that is installed can be used, and this app never installs one. "
            "Which modes each build can do is read from the program itself, not assumed.",
        )
        setters = self.wallpaper.setters if self.wallpaper is not None else wallpaper_tools.detect()
        if not setters:
            self._line("no setter installed: feh, xwallpaper and hsetroot are all missing")
        for name, setter in sorted(setters.items()):
            self._line(
                f"{name}: {setter.path}; modes {', '.join(setter.modes) or 'none'}; "
                f"per output: {setter.per_output}; "
                + ("solid colour: yes" if setter.colour else "solid colour: no")
            )
            if setter.detail:
                self._line(f"    {setter.detail}")
        for name, reason in wallpaper_tools.DEAD_SETTERS.items():
            self._line(reason)
        self._line(
            "Wayland-only, so not offered: " + ", ".join(wallpaper_tools.WAYLAND_ONLY) + "."
        )
        running = wallpaper_tools.managers_running()
        if running:
            self._line(
                f"running and re-setting the wallpaper on its own timer: {', '.join(running)}"
            )

    def _xsettings(self) -> None:
        state = self.gtk.xsettings() if self.gtk is not None else None
        if state is None:
            return
        self._heading(
            "Who owns XSETTINGS",
            "When a settings daemon owns XSETTINGS, GTK reads the daemon and not the settings "
            "file. The manager window is found by the _XSETTINGS_SETTINGS property it carries; "
            "xprop -root _XSETTINGS_S0 does not find it, because that is a selection.",
        )
        self._line(f"{state.owner}. {state.detail}".strip())
        if state.values:
            self._line(f"it publishes {len(state.values)} settings")

    def _status(self, asset) -> str:
        if asset.ok:
            return f"{asset.kind} {asset.name}: installed ({asset.path or asset.resolved})"
        if asset.status == "unchecked":
            return f"{asset.kind} {asset.name}: could not be checked: {asset.detail}"
        return f"{asset.kind} {asset.name}: missing: {asset.detail}"

    # -- the shell expects pages it can ask --------------------------------
    def changes(self) -> dict[str, str]:
        return {}

    def is_staged(self) -> bool:
        return False

    def paths(self) -> list:
        """Nothing is edited here, so the header says so."""
        return []
