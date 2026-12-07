"""The keybinding editor: a table of bindings, and a dialog that builds one.

Two rules shape it. A line the parser could not split into key and command is
shown but never edited: writing a plausible line over one the app did not
understand is how a config loses a binding. And the command side is built from
i3's own grammar, with a raw field for anything the forms do not cover, so the
editor never invents a command i3 would reject.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..parsers.bindings import Binding, FLAGS
from ..schema import commands

FLAG_LABELS = {
    "--release": "On key release",
    "--border": "Also on the border",
    "--whole-window": "Anywhere in the window",
    "--exclude-titlebar": "Not the title bar",
}


class KeyCapture(QLineEdit):
    """Click, press a chord, and it becomes Mod4+Shift+x."""

    captured = Signal(str)

    def __init__(self, value: str = "") -> None:
        super().__init__(value)
        self.setReadOnly(True)
        self.setPlaceholderText("Click here, then press the keys")
        self.setToolTip("Modifiers are taken from the keyboard as you press them.")
        self.setStyleSheet("font-family: monospace;")

    def _emit(self, text: str) -> None:
        self.setText(text)
        self.captured.emit(text)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt's name
        key = event.key()
        if key in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta):
            return
        parts: list[str] = []
        modifiers = event.modifiers()
        if modifiers & Qt.ControlModifier:
            parts.append("Control")
        if modifiers & Qt.AltModifier:
            parts.append("Mod1")
        if modifiers & Qt.ShiftModifier:
            parts.append("Shift")
        if modifiers & Qt.MetaModifier:
            parts.append("Mod4")
        name = QKeySequence(key).toString()
        if not name:
            return
        if len(name) == 1:
            name = name.lower()
        parts.append(name)
        self._emit("+".join(parts))

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt's name
        buttons = {
            Qt.LeftButton: "button1",
            Qt.MiddleButton: "button2",
            Qt.RightButton: "button3",
        }
        name = buttons.get(event.button())
        if name:
            self._emit(name)


class CommandBuilder(QWidget):
    """Command, form, and the arguments that form asks for."""

    changed = Signal()

    def __init__(self, command: str = "exec", form_label: str = "") -> None:
        super().__init__()
        self.values: dict[str, object] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        row = QHBoxLayout()
        self.command_combo = QComboBox()
        for entry in commands.COMMANDS:
            self.command_combo.addItem(f"{entry.name}  -  {entry.label}", entry.name)
        self.command_combo.addItem("Raw command", "__raw__")
        row.addWidget(self.command_combo, 2)

        self.form_combo = QComboBox()
        row.addWidget(self.form_combo, 3)
        layout.addLayout(row)

        self.raw = QLineEdit()
        self.raw.setPlaceholderText("The whole command, exactly as i3 should read it")
        self.raw.textChanged.connect(lambda *_a: self._refresh())
        layout.addWidget(self.raw)

        self.args_box = QWidget()
        self.args_form = QFormLayout(self.args_box)
        self.args_form.setContentsMargins(0, 0, 0, 0)
        self.args_form.setSpacing(6)
        layout.addWidget(self.args_box)

        self.preview = QLabel("")
        self.preview.setObjectName("previewLabel")
        self.preview.setWordWrap(True)
        layout.addWidget(self.preview)

        self.command_combo.currentIndexChanged.connect(self._command_changed)
        self.form_combo.currentIndexChanged.connect(self._form_changed)
        if command:
            index = self.command_combo.findData(command)
            if index >= 0:
                self.command_combo.setCurrentIndex(index)
        self._command_changed()
        if form_label:
            index = self.form_combo.findText(form_label)
            if index >= 0:
                self.form_combo.setCurrentIndex(index)

    # -- state ------------------------------------------------------------
    def _command(self) -> str:
        return self.command_combo.currentData()

    def _form(self):
        command = commands.BY_NAME.get(self._command())
        if command is None:
            return None
        label = self.form_combo.currentText()
        return command.form(label) or command.forms[0]

    def _command_changed(self) -> None:
        command = commands.BY_NAME.get(self._command())
        self.form_combo.blockSignals(True)
        self.form_combo.clear()
        self.form_combo.setEnabled(command is not None)
        if command is not None:
            for form in command.forms:
                self.form_combo.addItem(form.label)
        self.form_combo.blockSignals(False)
        self._form_changed()

    def _form_changed(self) -> None:
        while self.args_form.count():
            item = self.args_form.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.values = {}
        form = self._form()
        self.raw.setVisible(form is None)
        self.args_box.setVisible(form is not None)
        if form is not None:
            for arg in form.args:
                if arg.kind == commands.ENUM:
                    field: object = QComboBox()
                    field.addItems(list(arg.values))  # type: ignore[attr-defined]
                    field.currentTextChanged.connect(lambda *_a: self._refresh())  # type: ignore[attr-defined]
                else:
                    field = QLineEdit(arg.default)
                    if arg.kind == commands.NUMBER:
                        field.setPlaceholderText("a number")
                    field.textChanged.connect(lambda *_a: self._refresh())  # type: ignore[attr-defined]
                field.setToolTip(arg.help or arg.label)  # type: ignore[attr-defined]
                self.values[arg.key] = field
                label = arg.label + ("" if not arg.optional else " (optional)")
                self.args_form.addRow(label, field)  # type: ignore[arg-type]
        self._refresh()

    def _refresh(self) -> None:
        self.preview.setText(self.command_text())
        self.changed.emit()

    # -- value ------------------------------------------------------------
    def command_text(self) -> str:
        form = self._form()
        if form is None:
            return self.raw.text().strip()
        values = {}
        for key, field in self.values.items():
            values[key] = field.currentText() if isinstance(field, QComboBox) else field.text()
        return form.render(values)

    def problem(self) -> str | None:
        form = self._form()
        if form is None:
            return None if self.raw.text().strip() else "Type the command"
        values = {}
        for key, field in self.values.items():
            values[key] = field.currentText() if isinstance(field, QComboBox) else field.text()
        return commands.validate(form, values)


class BindingDialog(QDialog):
    """Build or edit one binding."""

    def __init__(
        self,
        binding: Binding | None = None,
        mode: str | None = None,
        modes: tuple[str, ...] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit binding" if binding else "Add binding")
        self.resize(640, 470)
        layout = QVBoxLayout(self)

        form = QFormLayout()
        self.kind = QComboBox()
        self.kind.addItems(["bindsym", "bindcode", "bind"])
        form.addRow("Kind", self.kind)

        self.capture = KeyCapture(binding.key if binding else "")
        form.addRow("Keys", self.capture)

        hint = QLabel("Click the field and press the chord. Mouse buttons work too.")
        hint.setEnabled(False)
        form.addRow("", hint)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("(top level)", "")
        for name in modes:
            self.mode_combo.addItem(f'mode "{name}"', name)
        if mode:
            index = self.mode_combo.findData(mode)
            if index >= 0:
                self.mode_combo.setCurrentIndex(index)
        form.addRow("Lives in", self.mode_combo)
        layout.addLayout(form)

        flags_row = QHBoxLayout()
        self.flag_boxes: dict[str, QCheckBox] = {}
        for flag in FLAGS[:4]:
            box = QCheckBox(FLAG_LABELS[flag])
            if binding and flag in binding.flags:
                box.setChecked(True)
            self.flag_boxes[flag] = box
            flags_row.addWidget(box)
        layout.addLayout(flags_row)

        layout.addWidget(QLabel("Command"))
        command_name, form_label, raw = self._split_command(binding.command if binding else "exec")
        self.builder = CommandBuilder(command_name, form_label)
        self.builder.setMaximumHeight(240)
        if raw is not None:
            self.builder.raw.setText(raw)
        layout.addWidget(self.builder, 1)

        buttons = QDialogButtonBox()
        buttons.addButton("Save", QDialogButtonBox.AcceptRole)
        buttons.addButton("Cancel", QDialogButtonBox.RejectRole)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if binding:
            index = self.kind.findText(binding.kind)
            if index >= 0:
                self.kind.setCurrentIndex(index)

    @staticmethod
    def _split_command(text: str) -> tuple[str, str, str | None]:
        """Reuse the builder when the command looks like one of its forms."""
        tokens = text.split()
        if not tokens:
            return "exec", "", None
        name = tokens[0]
        command = commands.BY_NAME.get(name)
        if command is None:
            return "__raw__", "", text
        for form in command.forms:
            literal = form.template.split("{")[0].strip()
            if text == form.template or (literal and text.startswith(literal)):
                return name, form.label, None
        return name, command.forms[0].label, None

    def _accept(self) -> None:
        if not self.capture.text().strip():
            QMessageBox.warning(self, "Keys", "Press the keys for this binding first.")
            return
        problem = self.builder.problem()
        if problem:
            QMessageBox.warning(self, "Command", problem)
            return
        self.accept()

    def binding(self) -> Binding:
        flags = tuple(flag for flag, box in self.flag_boxes.items() if box.isChecked())
        return Binding(
            self.kind.currentText(),
            flags,
            self.capture.text().strip(),
            self.builder.command_text().strip(),
            True,
        )

    def mode(self) -> str | None:
        return self.mode_combo.currentData() or None


class KeysPage(QWidget):
    """Every binding in the config, with staging for edit, delete and add."""

    edited = Signal()

    COLUMNS = ("Keys", "Command", "Mode", "Flags", "File")

    def __init__(self, session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.rows = session.binding_rows()
        self.ops: list[tuple] = []
        self._staged: dict[int, str] = {}
        self._current: int | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 20)
        layout.setSpacing(8)

        title = QLabel("Key bindings")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        blurb = QLabel(
            "Every bindsym, bindcode and bind in the config, including the ones inside modes. "
            "A line i3paw could not read is shown greyed out and is never edited."
        )
        blurb.setObjectName("pageBlurb")
        blurb.setWordWrap(True)
        layout.addWidget(blurb)

        toolbar = QHBoxLayout()
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter by key, command or mode")
        self.filter.textChanged.connect(self._apply_filter)
        toolbar.addWidget(self.filter, 1)

        self.edit_button = QPushButton("Edit")
        self.edit_button.clicked.connect(self._edit)
        toolbar.addWidget(self.edit_button)

        self.delete_button = QPushButton("Delete")
        self.delete_button.clicked.connect(self._delete)
        toolbar.addWidget(self.delete_button)

        self.add_button = QPushButton("Add binding")
        self.add_button.setObjectName("primaryButton")
        self.add_button.clicked.connect(self._add)
        toolbar.addWidget(self.add_button)
        layout.addLayout(toolbar)

        self.table = QTableWidget(len(self.rows), len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(list(self.COLUMNS))
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.itemDoubleClicked.connect(lambda *_a: self._edit())
        layout.addWidget(self.table, 1)

        self._fill()
        self._selection_changed()

    # -- table ------------------------------------------------------------
    def _fill(self) -> None:
        for index, row in enumerate(self.rows):
            binding = row.binding
            values = (
                binding.key if binding.understood else "(not understood)",
                binding.command,
                f'mode "{row.mode}"' if row.mode else "",
                " ".join(binding.flags),
                row.path.name,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.UserRole, index)
                if not binding.understood:
                    item.setForeground(Qt.gray)
                    item.setToolTip("i3paw could not split this line into keys and command")
                self.table.setItem(index, column, item)
        self.table.resizeColumnsToContents()
        widths = [180, 360, 120, 110, 90]
        for column, width in enumerate(widths[: self.table.columnCount()]):
            self.table.setColumnWidth(column, width)

    def _apply_filter(self, text: str) -> None:
        needle = text.strip().lower()
        for index in range(self.table.rowCount()):
            haystack = " ".join(
                (self.table.item(index, column).text() if self.table.item(index, column) else "").lower()
                for column in range(self.table.columnCount())
            )
            self.table.setRowHidden(index, bool(needle) and needle not in haystack)

    def select(self, index: int) -> None:
        """Select a row by position; also what a click ends up doing."""
        self._current = index
        self.table.setCurrentCell(index, 0)
        self.table.selectRow(index)
        self._selection_changed()

    def _selected(self) -> int | None:
        items = self.table.selectedItems()
        if items:
            index = items[0].data(Qt.UserRole)
            if index is not None:
                self._current = index
                return index
        return self._current

    def _selection_changed(self) -> None:
        items = self.table.selectedItems()
        if items and items[0].data(Qt.UserRole) is not None:
            self._current = items[0].data(Qt.UserRole)
        index = self._selected()
        readable = index is not None and self.rows[index].binding.understood
        self.edit_button.setEnabled(bool(readable))
        self.delete_button.setEnabled(bool(readable))

    # -- actions ----------------------------------------------------------
    def _edit(self) -> None:
        index = self._selected()
        if index is None:
            return
        row = self.rows[index]
        if not row.binding.understood:
            return
        dialog = BindingDialog(row.binding, row.mode, tuple(self.session.modes()), self)
        if dialog.exec() != QDialog.Accepted:
            return
        binding = dialog.binding()
        self.ops = [op for op in self.ops if not (op[0] == "edit" and op[1] is row)]
        self.ops.append(("edit", row, binding))
        self._mark(index, "edited")
        self.table.item(index, 0).setText(binding.key)
        self.table.item(index, 1).setText(binding.command)
        self.table.item(index, 3).setText(" ".join(binding.flags))
        self.edited.emit()

    def _delete(self) -> None:
        index = self._selected()
        if index is None:
            return
        row = self.rows[index]
        if not row.binding.understood:
            return
        self.ops = [op for op in self.ops if not (op[0] in ("edit", "delete") and op[1] is row)]
        self.ops.append(("delete", row))
        self._mark(index, "deleted")
        for column in range(self.table.columnCount()):
            item = self.table.item(index, column)
            font = item.font()
            font.setStrikeOut(True)
            item.setFont(font)
        self.edited.emit()

    def _add(self) -> None:
        dialog = BindingDialog(None, None, tuple(self.session.modes()), self)
        if dialog.exec() != QDialog.Accepted:
            return
        binding = dialog.binding()
        mode = dialog.mode()
        self.ops.append(("add", binding, mode))
        index = self.table.rowCount()
        self.table.insertRow(index)
        values = (
            binding.key,
            binding.command,
            f'mode "{mode}"' if mode else "",
            " ".join(binding.flags),
            (self.session.primary.name if self.session.primary else ""),
        )
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setData(Qt.UserRole, None)
            self.table.setItem(index, column, item)
        self._mark(index, "added")
        self.edited.emit()

    def _mark(self, index: int, state: str) -> None:
        self._staged[index] = state
        for column in range(self.table.columnCount()):
            cell = self.table.item(index, column)
            if cell is not None:
                cell.setForeground(Qt.gray if state == "deleted" else Qt.yellow)
                cell.setToolTip(state)

    # -- staging ----------------------------------------------------------
    def is_staged(self) -> bool:
        return bool(self.ops)

    def summary(self) -> str:
        if not self.ops:
            return ""
        return f"{len(self.ops)} binding change{'s' if len(self.ops) != 1 else ''}"

    def plan(self) -> list:
        if not self.ops:
            return []
        return self.session.plan_bindings(self.ops)

    def mark_clean(self) -> None:
        self.ops = []
        self._staged = {}
