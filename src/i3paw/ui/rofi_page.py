"""The launcher page: rofi's window, list and colours, widget by widget.

A rasi file is a list of sections, so the page is a list of sections: one group
per widget rofi documents, and the properties rofi reads on it. A property a
widget does not set is not "empty": rofi inherits it from ``*`` and from the
widget's parent, and the page says which of those it is rather than pretending
the value does not exist.

Three things the page states instead of hiding:

* rofi throws away everything above a ``@theme`` line, so a value that sits
  there is listed as having no effect.
* ``configuration`` holds rofi's behaviour (modi, keybindings, icon theme).
  The page reads it, shows it, and does not edit it.
* a font is only written when its family is installed, and the page names the
  ones that are not.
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

from ..schema import rofi as schema
from ..tools.rofi import font_family
from .editors import SettingRow


class RofiPage(QWidget):
    """Every property rofi reads, in the section it reads it from."""

    edited = Signal()

    def __init__(self, session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.rows: dict[tuple[str, str], SettingRow] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 12, 18, 12)
        outer.setSpacing(10)

        title = QLabel("The launcher")
        title.setObjectName("sectionTitle")
        outer.addWidget(title)

        self.blurb = QLabel("")
        self.blurb.setObjectName("pageBlurb")
        self.blurb.setWordWrap(True)
        outer.addWidget(self.blurb)

        self.gate_note = QLabel("")
        self.gate_note.setObjectName("pageBlurb")
        self.gate_note.setWordWrap(True)
        outer.addWidget(self.gate_note)

        self.behaviour_note = QLabel("")
        self.behaviour_note.setObjectName("pageBlurb")
        self.behaviour_note.setWordWrap(True)
        outer.addWidget(self.behaviour_note)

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
            f"rofi reads {names}, in that order, and the last file that sets a property wins. "
            "A @theme line resets the theme: anything written above it is thrown away, so a "
            "change is written to the file that decides the value, below that line."
        )
        self.gate_note.setText(f"{self.session.gate_note()}. {self.session.gate_limits()}.")
        self._note_behaviour()

        for widget in schema.WIDGETS:
            self._group(widget)
        self._note_unknown()
        self._note_duplicates()
        self.column.addStretch(1)
        self._note_staged()

    def _note_behaviour(self) -> None:
        configuration = self.session.configuration()
        if not configuration:
            self.behaviour_note.setText("")
            self.behaviour_note.setVisible(False)
            return
        modi = configuration.get("modi", "")
        icons = configuration.get("icon-theme", "")
        bits = []
        if modi:
            bits.append(f"modi = {modi}")
        if icons:
            bits.append(f"icon-theme = {icons}")
        text = (
            "rofi's behaviour lives in configuration { }, which this app reads and does not "
            "write: a look changes how the launcher looks, not what it launches."
        )
        if bits:
            text += " Here: " + ", ".join(bits) + "."
        self.behaviour_note.setText(text)
        self.behaviour_note.setVisible(True)

    def _group(self, widget: schema.Widget) -> None:
        heading = QLabel(widget.label)
        heading.setObjectName("sectionTitle")
        self.column.addWidget(heading)
        note = QLabel(f"{widget.blurb}  ({widget.name} {{ ... }})")
        note.setObjectName("pageBlurb")
        note.setWordWrap(True)
        self.column.addWidget(note)
        for setting in widget.all:
            raw = self.session.raw(widget.name, setting.name)
            row = SettingRow(setting, raw)
            row.set_badge(self._badge(widget.name, setting, raw))
            row.edited.connect(self._staged)
            self.rows[(widget.name, setting.name)] = row
            self.column.addWidget(row)

    def _badge(self, selector: str, setting, raw: str | None) -> str:
        """A quiet note beside a row whose value comes from somewhere else."""
        if raw is None:
            stale = self.session.stale_reason(selector, setting.name)
            if stale:
                return "no effect"
            if self.session.value_in_file(self.session.primary, "*", setting.name) is not None:
                return "from *"
            return ""
        if setting.name == "font":
            family = font_family(raw)
            installed = dict(
                (name, ok) for _selector, name, ok in self.session.fonts()
            ).get(family)
            if installed is False:
                return f"{family} is not installed"
        return ""

    def _note_unknown(self) -> None:
        pairs = self.session.unknown_properties()
        if not pairs:
            return
        lines = []
        for selector, prop in pairs:
            if prop:
                lines.append(f"{selector} {prop}: not a property rofi reads on {selector}")
            else:
                lines.append(f"{selector}: not a widget this app knows, so it is left alone")
        note = QLabel("In these files, but not read by rofi:\n" + "\n".join(lines))
        note.setObjectName("pageBlurb")
        note.setWordWrap(True)
        self.column.addWidget(note)

    def _note_duplicates(self) -> None:
        duplicates = self.session.duplicates()
        if not duplicates:
            return
        lines = [f"{path.name}: {selector} {prop} is set more than once" for path, selector, prop in duplicates]
        note = QLabel(
            "Set twice in one file, where rofi keeps the last one:\n" + "\n".join(lines)
        )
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
        where = ", ".join(self.changes())
        self.status.setText(f"Staged: {where}.")

    def changes(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for (selector, prop), row in self.rows.items():
            if row.is_staged():
                value = row.value()
                out[f"{selector} {prop}"] = "" if value is None else value
        return out

    def staged_count(self) -> int:
        return len(self.changes())

    def is_staged(self) -> bool:
        return self.staged_count() > 0

    def summary(self) -> str:
        count = self.staged_count()
        return f"{count} launcher setting{'s' if count != 1 else ''}"

    def plan(self) -> list:
        triples = []
        for name, value in self.changes().items():
            selector, prop = name.split(" ", 1)
            triples.append((selector, prop, value))
        return self.session.plan_changes(triples)
