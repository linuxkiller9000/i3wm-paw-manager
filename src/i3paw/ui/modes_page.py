"""Binding modes: what each mode binds, and the keys that enter and leave it.

A mode is a block of bindings. The key that enters it is an ordinary binding
outside the block whose command is ``mode "name"``, and the key that leaves is
one inside whose command is ``mode "default"``, so this page reads those two
from the same binding list the keys page shows.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .keys_page import BindingDialog


class ModesPage(QWidget):
    edited = Signal()

    COLUMNS = ("Mode", "Bindings", "Entered by", "Leaves with")

    def __init__(self, session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.ops: list[tuple] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 20)
        layout.setSpacing(8)

        title = QLabel("Binding modes")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        blurb = QLabel(
            'A mode is a block of bindings that takes over the keyboard until something '
            'sends you back. The binding that enters a mode is an ordinary binding whose '
            'command is mode "name".'
        )
        blurb.setObjectName("pageBlurb")
        blurb.setWordWrap(True)
        layout.addWidget(blurb)

        toolbar = QHBoxLayout()
        self.add_binding_button = QPushButton("Add binding to mode")
        self.add_binding_button.clicked.connect(self._add_binding)
        toolbar.addWidget(self.add_binding_button)
        self.new_button = QPushButton("New mode")
        self.new_button.setObjectName("primaryButton")
        self.new_button.clicked.connect(self._new_mode)
        toolbar.addWidget(self.new_button)
        toolbar.addStretch(1)
        self.staged_label = QLabel("")
        self.staged_label.setObjectName("pageBlurb")
        toolbar.addWidget(self.staged_label)
        layout.addLayout(toolbar)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(list(self.COLUMNS))
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        layout.addWidget(self.table, 1)

        self.refresh()

    def refresh(self) -> None:
        rows = self.session.binding_rows()
        modes = list(self.session.modes())
        for op in self.ops:
            if op[0] == "newmode" and op[1] not in modes:
                modes.append(op[1])
        for op in self.ops:
            if op[0] == "add" and op[2] and op[2] not in modes:
                modes.append(op[2])

        self.table.setRowCount(len(modes))
        for index, name in enumerate(modes):
            inside = [row for row in rows if row.mode == name]
            enters = [
                row.binding.key for row in rows
                if row.mode is None and row.binding.command.strip() == f'mode "{name}"'
            ]
            leaves = [
                row.binding.key for row in inside
                if row.binding.command.strip() == 'mode "default"'
            ]
            added = [op[1].key for op in self.ops if op[0] == "add" and op[2] == name]
            values = (
                f'mode "{name}"',
                str(len(inside) + len(added)),
                ", ".join(enters) or "nothing yet",
                ", ".join(leaves) or "nothing yet",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.UserRole, name)
                self.table.setItem(index, column, item)
        self.table.resizeColumnsToContents()
        self.staged_label.setText(
            f"{len(self.ops)} staged change{'s' if len(self.ops) != 1 else ''}" if self.ops else ""
        )

    def _current_mode(self) -> str | None:
        items = self.table.selectedItems()
        if not items:
            QMessageBox.information(self, "Binding modes", "Pick a mode first.")
            return None
        return items[0].data(Qt.UserRole)

    def _add_binding(self) -> None:
        mode = self._current_mode()
        if mode is None:
            return
        dialog = BindingDialog(None, mode, tuple(self.session.modes()), self)
        if dialog.exec() != QDialog.Accepted:
            return
        self.ops.append(("add", dialog.binding(), mode))
        self.refresh()
        self.edited.emit()

    def _new_mode(self) -> None:
        name, ok = QInputDialog.getText(self, "New mode", "Mode name:")
        if not ok or not name.strip():
            return
        name = name.strip()
        if name in self.session.modes() or any(op[0] == "newmode" and op[1] == name for op in self.ops):
            QMessageBox.warning(self, "New mode", f'mode "{name}" already exists.')
            return
        self.ops.append(("newmode", name))
        self.refresh()
        self.edited.emit()

    def is_staged(self) -> bool:
        return bool(self.ops)

    def summary(self) -> str:
        return f"{len(self.ops)} mode change{'s' if len(self.ops) != 1 else ''}" if self.ops else ""

    def plan(self) -> list:
        return self.session.plan_bindings(self.ops) if self.ops else []

    def mark_clean(self) -> None:
        self.ops = []
        self.refresh()
