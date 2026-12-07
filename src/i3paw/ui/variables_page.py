"""Variables: set lines across the whole include chain, with rename.

Renaming rewrites every reference, not just the definition, and it walks the
files i3 actually reads, so a ``$ws1`` used in an included file moves with the
definition it came from.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


class _VariableRow(QFrame):
    edited = Signal()
    rename_requested = Signal(str)

    def __init__(self, name: str, value: str, path, entry: object) -> None:
        super().__init__()
        self.name = name
        self.original_name = name
        self.entry = entry
        self._initial = value
        self.path = path

        line = QHBoxLayout(self)
        line.setContentsMargins(12, 6, 12, 6)
        line.setSpacing(10)

        label = QLabel(name)
        label.setMinimumWidth(150)
        label.setStyleSheet("font-family: monospace;")
        line.addWidget(label)

        self.field = QLineEdit(value)
        self.field.setMaximumWidth(460)
        self.field.textChanged.connect(lambda *_a: self._changed())
        line.addWidget(self.field, 1)

        where = QLabel(path.name)
        where.setEnabled(False)
        where.setFixedWidth(110)
        where.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        line.addWidget(where)

        button = QPushButton("Rename…")
        button.setFixedWidth(90)
        button.clicked.connect(lambda: self.rename_requested.emit(self.name))
        line.addWidget(button)

    def _changed(self) -> None:
        staged = self.field.text() != self._initial
        self.setProperty("staged", staged)
        self.style().unpolish(self)
        self.style().polish(self)
        self.edited.emit()

    def value(self) -> str:
        return self.field.text()

    def initial(self) -> str:
        return self._initial

    def mark_clean(self) -> None:
        self._initial = self.field.text()
        self.setProperty("staged", False)
        self.style().unpolish(self)
        self.style().polish(self)


class VariablesPage(QWidget):
    edited = Signal()

    def __init__(self, session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.rows: list[_VariableRow] = []
        self.renames: list[tuple[str, str]] = []
        self.entries: dict[str, object] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll)

        inner = QWidget()
        box = QVBoxLayout(inner)
        box.setContentsMargins(20, 16, 20, 24)
        box.setSpacing(2)

        title = QLabel("Variables")
        title.setObjectName("pageTitle")
        box.addWidget(title)
        blurb = QLabel(
            "Every set line i3 reads, including included files. Renaming a variable "
            "rewrites the definition and every reference to it."
        )
        blurb.setObjectName("pageBlurb")
        blurb.setWordWrap(True)
        box.addWidget(blurb)
        box.addSpacing(8)

        for path, entry, name, value in session.variables():
            self.entries[name] = entry
            row = _VariableRow(name, value, path, entry)
            row.edited.connect(lambda *_a: self.edited.emit())
            row.rename_requested.connect(self._ask_rename)
            self.rows.append(row)
            box.addWidget(row)

        if not self.rows:
            empty = QLabel("No set lines in this config.")
            empty.setEnabled(False)
            box.addWidget(empty)

        box.addStretch(1)
        scroll.setWidget(inner)

    def _ask_rename(self, name: str) -> None:
        new, ok = QInputDialog.getText(
            self, "Rename variable", f"Rename {name} to:", text=name.lstrip("$")
        )
        if not ok:
            return
        new = new.strip()
        if not new or new.lstrip("$") == name.lstrip("$"):
            return
        if not new.startswith("$"):
            new = "$" + new
        if new in self.entries:
            QMessageBox.warning(self, "Rename variable", f"{new} already exists.")
            return
        self.renames.append((name, new))
        for row in self.rows:
            if row.name == name:
                row.name = new
                row.field.setReadOnly(True)
        self.edited.emit()

    def variables(self) -> list[tuple[str, str]]:
        """(variable name, new value) for every row the user edited."""
        out: list[tuple[str, str]] = []
        for row in self.rows:
            if row.value() != row.initial():
                out.append((row.original_name, row.value()))
        return out

    def mark_clean(self) -> None:
        for row in self.rows:
            row.mark_clean()
        self.renames = []
