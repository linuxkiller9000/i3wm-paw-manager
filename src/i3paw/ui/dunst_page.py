"""The notifications page: what dunst reads, grouped the way its config is.

Three groups, because that is how a dunstrc is shaped: the global section, the
urgency sections that decide how a notification of each urgency looks, and the
experimental section. A key the current dunst no longer reads is named at the
bottom with what replaced it, so a config carried over from an older dunst says
why instead of just being ignored.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..config import daemons
from ..schema import dunst as schema
from ..tools.dunst import DunstControl, unquote
from .editors import SettingRow


class DunstPage(QWidget):
    """Every setting dunst reads, in the section it reads it from."""

    edited = Signal()

    def __init__(self, session, parent: QWidget | None = None, daemon_summary=None, control=None) -> None:
        super().__init__(parent)
        self.session = session
        self.daemon_summary = daemon_summary or daemons.summary
        self.control = control if control is not None else DunstControl()
        self.live = None
        self.rows: dict[tuple[str, str], SettingRow] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 12, 18, 12)
        outer.setSpacing(10)

        title = QLabel("Notifications")
        title.setObjectName("sectionTitle")
        outer.addWidget(title)

        self.blurb = QLabel("")
        self.blurb.setObjectName("pageBlurb")
        self.blurb.setWordWrap(True)
        outer.addWidget(self.blurb)

        self.daemon_note = QLabel("")
        self.daemon_note.setObjectName("pageBlurb")
        self.daemon_note.setWordWrap(True)
        outer.addWidget(self.daemon_note)

        # The live half: what the running daemon is doing, and the four things a
        # person wants from a notification daemon that a config file cannot do.
        # Every button is enabled by what this dunstctl actually offers, so an
        # older dunst shows fewer buttons instead of buttons that fail.
        self.live_status = QLabel("")
        self.live_status.setObjectName("pageBlurb")
        self.live_status.setWordWrap(True)
        outer.addWidget(self.live_status)

        buttons = QWidget()
        self.button_row = QHBoxLayout(buttons)
        self.button_row.setContentsMargins(0, 0, 0, 0)
        self.test_button = QPushButton("Send a test notification")
        self.test_button.clicked.connect(self._send_test)
        self.pause_button = QPushButton("Pause")
        self.pause_button.clicked.connect(self._toggle_pause)
        self.close_button = QPushButton("Close what is showing")
        self.close_button.clicked.connect(self._close_all)
        self.history_button = QPushButton("Bring back the last one")
        self.history_button.clicked.connect(self._pop_history)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh_live)
        for button in (
            self.test_button,
            self.pause_button,
            self.close_button,
            self.history_button,
            self.refresh_button,
        ):
            self.button_row.addWidget(button)
        self.button_row.addStretch(1)
        outer.addWidget(buttons)

        self.action_note = QLabel("")
        self.action_note.setObjectName("pageBlurb")
        self.action_note.setWordWrap(True)
        self.action_note.setVisible(False)
        outer.addWidget(self.action_note)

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
        files = self.session.files()
        names = ", ".join(path.name for path in files)
        self.blurb.setText(
            f"dunst reads {names}, in that order: the last file that sets a key decides it. "
            "A change is written to the file that decides the value, not to the first one."
        )
        self._group("Global", "global", schema.GLOBAL)
        for section in self.session.urgency_sections():
            self._group(
                f"[{section}]",
                section,
                schema.URGENCY,
                blurb="The six keys an urgency section takes. Anything else here is a key "
                "dunst reads only in [global].",
            )
        self._group("Experimental", "experimental", schema.EXPERIMENTAL)
        self.daemon_note.setText(self.daemon_summary())
        self.daemon_note.setVisible(bool(self.daemon_note.text()))
        self.refresh_live()
        self._note_unknown()
        self.column.addStretch(1)
        self._note_staged()

    def _group(self, title: str, section: str, settings, blurb: str = "") -> None:
        heading = QLabel(title)
        heading.setObjectName("sectionTitle")
        self.column.addWidget(heading)
        if blurb:
            note = QLabel(blurb)
            note.setObjectName("pageBlurb")
            note.setWordWrap(True)
            self.column.addWidget(note)
        for setting in settings:
            raw = self.session.raw(section, setting.name)
            row = SettingRow(setting, None if raw is None else unquote(raw))
            row.edited.connect(self._staged)
            self.rows[(section, setting.name)] = row
            self.column.addWidget(row)

    def _note_unknown(self) -> None:
        lines: list[str] = []
        for section in ["global", *self.session.urgency_sections(), "experimental"]:
            for key, reason in self.session.unknown_keys(section):
                if reason:
                    lines.append(f"[{section}] {key}: {reason}")
                else:
                    lines.append(f"[{section}] {key}: not a key dunst reads in this section")
        if not lines:
            return
        note = QLabel(
            "In this file but not read by this dunst:\n" + "\n".join(lines)
        )
        note.setObjectName("pageBlurb")
        note.setWordWrap(True)
        self.column.addWidget(note)

    # -- the live half ----------------------------------------------------
    def refresh_live(self) -> None:
        """Ask the daemon what it is doing and enable only what it can be told."""
        self.live = self.control.live()
        self.live_status.setText(self.live.state_line())
        self.test_button.setEnabled(self.live.running)
        self.pause_button.setEnabled(self.live.can("set-paused"))
        self.pause_button.setText("Resume" if self.live.paused else "Pause")
        self.close_button.setEnabled(self.live.can("close-all"))
        self.history_button.setEnabled(self.live.can("history-pop"))

    def _act(self, message: str) -> None:
        self.action_note.setText(message)
        self.action_note.setVisible(True)
        self.refresh_live()

    def _send_test(self) -> None:
        self._act(self.control.send_test())

    def _toggle_pause(self) -> None:
        paused = bool(self.live.paused) if self.live is not None else False
        self._act(self.control.set_paused(not paused))

    def _close_all(self) -> None:
        self._act(self.control.close_all())

    def _pop_history(self) -> None:
        self._act(self.control.pop_history())

    # -- staging ----------------------------------------------------------
    def _staged(self, *_args) -> None:
        self._note_staged()
        self.edited.emit()

    def _note_staged(self) -> None:
        count = self.staged_count()
        if not count:
            self.status.setText("")
            return
        where = ", ".join(self.changes())  # the keys are "section key" already
        self.status.setText(f"Staged: {where}.")

    def changes(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for (section, key), row in self.rows.items():
            if row.is_staged():
                value = row.value()
                out[f"{section} {key}"] = "" if value is None else value
        return out

    def staged_count(self) -> int:
        return len(self.changes())

    def is_staged(self) -> bool:
        return self.staged_count() > 0

    def summary(self) -> str:
        count = self.staged_count()
        return f"{count} notification setting{'s' if count != 1 else ''}"

    def plan(self) -> list:
        triples = []
        for name, value in self.changes().items():
            section, key = name.split(" ", 1)
            triples.append((section, key, value))
        return self.session.plan_changes(triples)
