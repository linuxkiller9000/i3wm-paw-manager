"""The appearance page: the GTK settings file, the icons, the cursors, the daemon.

This is the page that has to be honest about a hard fact: on X11 a theme name can
be written into ``~/.config/gtk-3.0/settings.ini`` and still not be what the
desktop is drawing, because a settings daemon owns XSETTINGS and the file is only
the fallback GTK reads when no daemon is running. So the page does three things
in one place:

* it shows which daemon owns XSETTINGS and what that daemon is publishing right
  now, read from the XSETTINGS property itself rather than from a config file it
  might not be reading;
* it writes only names that are installed, through the shared asset gate, and
  names the ones that are not instead of writing them;
* after a write it says what became of each value: taken, overridden by the
  daemon, or unverifiable from here.

The limits are printed on the page as limits: libadwaita applications ignore the
theme name, GTK2 applications need ``~/.gtkrc-2.0``, Flatpak applications need a
theme runtime extension, Qt applications ignore all of it, and GTK3 has no
monospace font key at all.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..schema import appearance as schema
from ..tools.gtk import XSETTINGS_NAMES
from .editors import SettingRow

LIMITS = (
    "A libadwaita application draws its own theme and ignores the theme name. It does "
    "honour the dark preference, and colours through user CSS, which is a separate channel.",
    "A GTK2 application reads ~/.gtkrc-2.0 and nothing else; this page does not write it.",
    "A Flatpak application reads the theme through the portal and needs a "
    "org.gtk.Gtk3theme runtime extension for the name to mean anything.",
    "Qt applications ignore all of this; they need qt6ct or Kvantum and an environment "
    "variable, which is out of scope here.",
    "GTK3 has no monospace font key. The monospace family reaches GTK through gsettings or "
    "fontconfig, neither of which this app writes.",
    "GTK_THEME, GTK_ICON_THEME and XCURSOR_THEME in an i3 exec line override all of this, and "
    "exec lines are not this app's to edit.",
)


class AppearancePage(QWidget):
    """GTK settings, icon and cursor themes, and who is really in charge."""

    edited = Signal()

    def __init__(self, session, parent: QWidget | None = None, *, xsettings=None) -> None:
        super().__init__(parent)
        self.session = session
        self.xsettings = xsettings or session.xsettings
        self.rows: dict[str, SettingRow] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 12, 18, 12)
        outer.setSpacing(10)

        title = QLabel("Appearance")
        title.setObjectName("pageTitle")
        outer.addWidget(title)

        self.blurb = QLabel("")
        self.blurb.setObjectName("pageBlurb")
        self.blurb.setWordWrap(True)
        outer.addWidget(self.blurb)

        self.daemon_note = QLabel("")
        self.daemon_note.setObjectName("pageBlurb")
        self.daemon_note.setWordWrap(True)
        outer.addWidget(self.daemon_note)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.body = QWidget()
        self.column = QVBoxLayout(self.body)
        self.column.setContentsMargins(0, 0, 8, 0)
        self.column.setSpacing(0)
        self.scroll.setWidget(self.body)
        outer.addWidget(self.scroll, 1)

        self.status = QLabel("")
        self.status.setObjectName("pageBlurb")
        self.status.setWordWrap(True)
        outer.addWidget(self.status)

        self.reload()

    # -- loading ----------------------------------------------------------
    def reload(self) -> None:
        while self.column.count():
            item = self.column.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.rows = {}
        if not self.session.exists:
            self.blurb.setText(
                f"{self.session.path} does not exist. This app edits the file GTK reads and "
                "does not create it: a settings file it invented would replace the defaults "
                "the toolkit chose."
            )
            self.daemon_note.setText(self._daemon_text())
            self.daemon_note.setVisible(bool(self.daemon_note.text()))
            self._note_limits()
            # Without a stretch the note is the only thing in the column, so the
            # layout hands it the whole height and the text is drawn in the
            # middle of it, which reads as a page with a hole in it.
            self.column.addStretch(1)
            self._note_staged()
            return
        self.blurb.setText(
            f"{self.session.path.name} holds the keys GTK3 reads when no settings daemon is "
            "running. A change is written here, then checked against what the desktop is "
            "actually publishing."
        )
        self.daemon_note.setText(self._daemon_text())
        self.daemon_note.setVisible(bool(self.daemon_note.text()))
        for setting in schema.GTK_SETTINGS:
            value = self.session.value(setting)
            row = SettingRow(setting, value)
            row.edited.connect(self._staged)
            self.rows[setting.name] = row
            self.column.addWidget(row)
            self._annotate(setting, row, value)
        self._note_unknown()
        self._note_gaps()
        self._note_claims()
        self._note_limits()
        self.column.addStretch(1)
        self._note_staged()

    def _annotate(self, setting, row: SettingRow, value: str | None) -> None:
        """Say what is installed for a theme row, and mark a name that is not."""
        if setting.name in ("gtk-theme-name", "gtk-icon-theme-name", "gtk-cursor-theme-name"):
            names = {
                "gtk-theme-name": self.session.gtk_themes,
                "gtk-icon-theme-name": self.session.icon_themes,
                "gtk-cursor-theme-name": self.session.cursor_themes,
            }[setting.name]()
            hint = QLabel(
                "installed: " + (", ".join(names[:12]) if names else "none found")
                + (f", and {len(names) - 12} more" if len(names) > 12 else "")
            )
            hint.setObjectName("pageBlurb")
            hint.setWordWrap(True)
            self.column.addWidget(hint)
            if value:
                asset = self.session.theme_asset(setting.name, value)
                if asset is not None and not asset.ok:
                    row.badge.setText("not installed")
                    row.badge.setVisible(True)
                    row.badge.setToolTip(asset.detail)
        elif setting.name == "gtk-font-name" and value:
            asset = self.session.gate.font_string(value)
            if not asset.ok:
                row.badge.setText("family missing")
                row.badge.setVisible(True)
                row.badge.setToolTip(asset.detail)

    def _daemon_text(self) -> str:
        state = self.xsettings()
        lines: list[str] = []
        if state.running:
            lines.append(
                f"XSETTINGS is published by {state.owner}"
                + (f" (pid {state.pid})" if state.pid else "")
                + ". That daemon, not this file, is what GTK applications read."
            )
            published = [
                f"  {XSETTINGS_NAMES[key]} = {state.published(key)}"
                for key in XSETTINGS_NAMES
                if state.published(key) is not None
            ]
            if published:
                lines.append("What it publishes right now:")
                lines.extend(published)
            else:
                lines.append(
                    "It publishes none of the settings this page manages, so they cannot be "
                    "compared."
                )
        else:
            lines.append(
                "No XSETTINGS manager is running, so GTK reads this file directly: "
                + (state.detail or "nothing owns the XSETTINGS selection")
                + "."
            )
        return "\n".join(lines)

    def _note_unknown(self) -> None:
        unknown = self.session.unknown_keys()
        if not unknown:
            return
        note = QLabel(
            "In this file and left alone:\n"
            + "\n".join(f"  {key}: {reason}" for key, reason in unknown)
        )
        note.setObjectName("pageBlurb")
        note.setWordWrap(True)
        self.column.addWidget(note)

    def _note_gaps(self) -> None:
        if not self.session.gaps:
            return
        note = QLabel(
            "Left alone, because this machine does not have it:\n"
            + "\n".join(gap.line() for gap in self.session.gaps)
        )
        note.setObjectName("pageBlurb")
        note.setWordWrap(True)
        self.column.addWidget(note)

    def _note_claims(self) -> None:
        claims = getattr(self.session, "claims", [])
        if not claims:
            return
        note = QLabel(
            "What became of the last write:\n"
            + "\n".join(f"  {key}: {sentence}" for key, _state, sentence in claims)
        )
        note.setObjectName("pageBlurb")
        note.setWordWrap(True)
        self.column.addWidget(note)

    def _note_limits(self) -> None:
        note = QLabel("What this channel cannot do:\n" + "\n".join("  " + line for line in LIMITS))
        note.setObjectName("pageBlurb")
        note.setWordWrap(True)
        self.column.addWidget(note)

    # -- staging ----------------------------------------------------------
    def _staged(self, *_args) -> None:
        self._note_staged()
        self.edited.emit()

    def _note_staged(self) -> None:
        count = self.staged_count()
        if not count:
            self.status.setText("")
            return
        self.status.setText("Staged: " + ", ".join(sorted(self.changes())) + ".")

    def changes(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for key, row in self.rows.items():
            if row.is_staged():
                value = row.value()
                out[key] = "" if value is None else value
        return out

    def staged_count(self) -> int:
        return len(self.changes())

    def is_staged(self) -> bool:
        return self.staged_count() > 0

    def summary(self) -> str:
        count = self.staged_count()
        return f"{count} appearance setting{'s' if count != 1 else ''}"

    def plan(self) -> list:
        if not self.is_staged():
            return []
        edit = self.session.plan_options(self.changes())
        return [edit] if edit is not None else []

    def paths(self) -> list:
        """The file this page edits, for the path in the header."""
        return self.session.files()
