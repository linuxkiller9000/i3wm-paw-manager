"""The wintypes grid: fifteen window types against the eight per-type options.

Each cell is one of picom's per-window-type settings. A cell left unset is not
written at all, because picom treats "not mentioned" differently from "set to
the same value as the global default".
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..schema import picom as schema

UNSET = "unset"


class WintypesPage(QWidget):
    edited = Signal()

    def __init__(self, session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.cells: dict[tuple[str, str], QWidget] = {}
        self._initial: dict[tuple[str, str], str | None] = {}
        current = session.wintypes()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll)

        inner = QWidget()
        box = QVBoxLayout(inner)
        box.setContentsMargins(20, 16, 20, 24)
        box.setSpacing(6)

        title = QLabel("Window types")
        title.setObjectName("pageTitle")
        box.addWidget(title)
        blurb = QLabel(
            "Fifteen window types by the eight options picom lets you set per type. "
            "Unset means picom falls back to the global option; it is not the same as "
            "setting the value the global option already has."
        )
        blurb.setObjectName("pageBlurb")
        blurb.setWordWrap(True)
        box.addWidget(blurb)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        grid.setContentsMargins(0, 10, 0, 0)

        for column, option in enumerate(schema.WINTYPE_OPTIONS, start=1):
            head = QLabel(option.label)
            head.setObjectName("columnHead")
            head.setWordWrap(True)
            head.setMinimumWidth(96)
            head.setToolTip(option.help or option.name)
            grid.addWidget(head, 0, column)

        for row, wintype in enumerate(schema.WINTYPES, start=1):
            name = QLabel(wintype)
            name.setObjectName("rowHead")
            name.setMinimumWidth(150)
            name.setToolTip(schema.WINTYPE_HELP.get(wintype, ""))
            grid.addWidget(name, row, 0)
            values = current.get(wintype, {})
            for column, option in enumerate(schema.WINTYPE_OPTIONS, start=1):
                literal = values.get(option.name)
                if option.kind == "bool":
                    cell = QComboBox()
                    cell.addItems([UNSET, "yes", "no"])
                    if literal is not None:
                        cell.setCurrentText("yes" if literal.strip() == "true" else "no")
                else:
                    cell = QLineEdit()
                    cell.setPlaceholderText(UNSET)
                    if literal is not None:
                        cell.setText(literal.strip())
                cell.setMaximumWidth(120)
                cell.setToolTip(f"{wintype} {option.name}")
                if isinstance(cell, QComboBox):
                    cell.currentTextChanged.connect(lambda *_a: self.edited.emit())
                else:
                    cell.textChanged.connect(lambda *_a: self.edited.emit())
                grid.addWidget(cell, row, column)
                key = (wintype, option.name)
                self.cells[key] = cell
                # Compare against what the cell shows, not the literal: a bool
                # written as false is shown as no, and that is not an edit.
                self._initial[key] = self._read(cell)

        grid.setColumnStretch(len(schema.WINTYPE_OPTIONS) + 1, 1)
        box.addLayout(grid)
        box.addStretch(1)
        scroll.setWidget(inner)

    # -- staging ----------------------------------------------------------
    @staticmethod
    def _read(cell: QWidget) -> str | None:
        if isinstance(cell, QComboBox):
            text = cell.currentText()
            return None if text == UNSET else text
        text = cell.text().strip()
        return text or None

    def cells_changed(self) -> dict[tuple[str, str], str | None]:
        out: dict[tuple[str, str], str | None] = {}
        for key, cell in self.cells.items():
            value = self._read(cell)
            if value != self._initial.get(key):
                out[key] = value
        return out

    def summary(self) -> str:
        return f"{len(self.cells_changed())} window-type cells"

    def is_staged(self) -> bool:
        return bool(self.cells_changed())

    def mark_clean(self) -> None:
        for key, cell in self.cells.items():
            self._initial[key] = self._read(cell)
