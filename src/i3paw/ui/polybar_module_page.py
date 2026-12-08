"""The polybar module editor: the sections in the file, and what each one reads.

The left side is the modules the file defines, in file order. The right side is
the options of the selected one, from the schema, so an option polybar does not
read for that module cannot be typed in. A module is created or removed whole,
because its type is what makes it that module; one operation is staged at a
time, and only for one section, so two edits can never be built from the same
baseline.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QMessageBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..schema import modules as module_schema
from .editors import SettingRow
from .format_editor import FormatEditor


class PolybarModulePage(QWidget):
    """The [module/...] sections: create, remove, and their options."""

    edited = Signal()

    def __init__(self, session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.module: str | None = None
        self.rows: dict[str, SettingRow] = {}
        self.pending: tuple | None = None
        self._loading = True

        outer = QHBoxLayout(self)
        outer.setContentsMargins(18, 12, 18, 12)
        outer.setSpacing(14)

        # -- left: the list, and the two whole-section operations
        left = QVBoxLayout()
        left.setSpacing(8)
        heading = QLabel("Modules")
        heading.setObjectName("sectionTitle")
        left.addWidget(heading)
        self.list = QListWidget()
        self.list.setMinimumWidth(240)
        self.list.setMaximumWidth(300)
        left.addWidget(self.list, 1)

        new_frame = QFrame()
        new_frame.setObjectName("settingRow")
        new_box = QVBoxLayout(new_frame)
        new_box.setContentsMargins(10, 8, 10, 8)
        new_box.setSpacing(6)
        new_box.addWidget(QLabel("New module"))
        self.new_name = QLineEdit()
        self.new_name.setPlaceholderText("name, e.g. battery")
        new_box.addWidget(self.new_name)
        self.new_type = QComboBox()
        for module in module_schema.MODULES:
            self.new_type.addItem(f"{module.type}", module.type)
        new_box.addWidget(self.new_type)
        self.create_button = QPushButton("Create")
        self.create_button.clicked.connect(self.create)
        new_box.addWidget(self.create_button)
        left.addWidget(new_frame)

        self.remove_button = QPushButton("Remove this module")
        self.remove_button.clicked.connect(self.remove)
        left.addWidget(self.remove_button)
        outer.addLayout(left)

        # -- right: the options of the selected module
        right = QVBoxLayout()
        right.setSpacing(8)
        self.title = QLabel("")
        self.title.setObjectName("sectionTitle")
        right.addWidget(self.title)
        self.blurb = QLabel("")
        self.blurb.setObjectName("pageBlurb")
        self.blurb.setWordWrap(True)
        right.addWidget(self.blurb)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.body = QWidget()
        self.column = QVBoxLayout(self.body)
        self.column.setContentsMargins(0, 0, 8, 0)
        self.column.setSpacing(0)
        self.scroll.setWidget(self.body)
        right.addWidget(self.scroll, 1)

        self.status = QLabel("")
        self.status.setObjectName("pageBlurb")
        self.status.setWordWrap(True)
        right.addWidget(self.status)
        outer.addLayout(right, 1)

        self.list.currentRowChanged.connect(self._select)
        self._loading = False
        self.reload()

    # -- loading ----------------------------------------------------------
    def reload(self) -> None:
        self._loading = True
        names = self.session.modules()
        self.list.clear()
        for name in names:
            item = QListWidgetItem(f"{name}    {self.session.module_type(name) or '(no type)'}")
            self.list.addItem(item)
        if self.module not in names:
            self.module = names[0] if names else None
        if self.module:
            self.list.setCurrentRow(names.index(self.module))
        self.pending = None
        self._load_options()
        self._loading = False

    def _load_options(self) -> None:
        while self.column.count():
            item = self.column.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # Take it out of the layout and off the screen before it is
                # deleted, or the old rows stay drawn under the new ones.
                widget.setParent(None)
                widget.deleteLater()
        self.rows = {}
        if self.module is None:
            self.title.setText("No modules")
            self.blurb.setText("This file defines no [module/...] section yet.")
            self.status.setText("")
            return
        type_value = self.session.module_type(self.module) or ""
        found = module_schema.module_for(type_value)
        self.title.setText(f"[module/{self.module}]")
        if found is None:
            self.blurb.setText(
                f"type = {type_value or '(missing)'} is not a module this app knows, so its "
                "options are shown from the file as they are and cannot be edited here."
            )
            for entry in self.session._doc().entries():
                if entry.section != f"module/{self.module}":
                    continue
                row = QLabel(f"{entry.key} = {entry.value}")
                row.setObjectName("settingRow")
                self.column.addWidget(row)
            self.column.addStretch(1)
            return
        self.blurb.setText(found.blurb)
        for setting in found.settings:
            value = self.session.raw(f"module/{self.module}", setting.name)
            if module_schema.is_format_key(found, setting.name):
                row = FormatEditor(found, setting, value)
            else:
                row = SettingRow(setting, value)
            row.edited.connect(self._staged)
            self.rows[setting.name] = row
            self.column.addWidget(row)
        self.column.addStretch(1)
        self._note_warnings()

    def _note_warnings(self) -> None:
        if self.module is None:
            return
        unknown = self.session.unknown_module_keys(self.module)
        if unknown:
            self.status.setText(
                f"{', '.join(unknown)} in this section is not an option this module reads; "
                "polybar ignores it."
            )
        else:
            self.status.setText("")

    # -- staging ----------------------------------------------------------
    def _staged(self, *_args) -> None:
        self.pending = ("options", self.module, self.option_changes())
        self.edited.emit()

    def option_changes(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for key, row in self.rows.items():
            if row.is_staged():
                value = row.value()
                out[key] = "" if value is None else value
        return out

    def changes(self) -> dict[str, str]:
        """What is staged, counted the way the footer counts it.

        An option change is one entry per option; creating or removing a whole
        section is one entry with the section named, so the footer never says
        "1 change" for a create that touches a dozen lines.
        """
        if self.pending is None:
            return {}
        kind = self.pending[0]
        if kind == "options":
            return dict(self.pending[2])
        if kind == "create":
            return {f"+ [module/{self.pending[1]}]": self.pending[2]}
        return {f"- [module/{self.pending[1]}]": ""}

    def staged_count(self) -> int:
        if self.pending is None:
            return 0
        kind = self.pending[0]
        if kind == "options":
            return len(self.pending[2])
        return 1

    def summary(self) -> str:
        if self.pending is None:
            return ""
        kind = self.pending[0]
        if kind == "create":
            return f"a new [module/{self.pending[1]}]"
        if kind == "remove":
            return f"no [module/{self.pending[1]}]"
        return f"{len(self.pending[2])} option(s) of [module/{self.pending[1]}]"

    def is_staged(self) -> bool:
        return self.staged_count() > 0

    def plan(self) -> list:
        if self.pending is None:
            return []
        kind = self.pending[0]
        if kind == "create":
            edit = self.session.plan_add_module(self.pending[1], self.pending[2])
        elif kind == "remove":
            edit = self.session.plan_remove_module(self.pending[1])
        else:
            edit = self.session.plan_module_options(self.pending[1], self.pending[2])
        return [edit] if edit is not None else []

    # -- operations -------------------------------------------------------
    def create(self) -> None:
        name = self.new_name.text().strip()
        type_value = self.new_type.currentData() or self.new_type.currentText()
        try:
            edit = self.session.plan_add_module(name, type_value)
        except (KeyError, ValueError) as error:
            self.status.setText(str(error))
            return
        self.pending = ("create", name, type_value)
        self.status.setText(f"Staged: a new [module/{name}] with type = {type_value}.")
        self.edited.emit()

    def remove_message(self) -> str:
        """What the confirmation says, readable without opening a dialog."""
        name = self.module or ""
        count = self.session.module_option_count(name) if name else 0
        options = f"{count} option" + ("" if count == 1 else "s")
        return (
            f"Remove [module/{name}] and the {options} it sets from "
            f"{self.session.primary.name if self.session.primary else 'the file'}?\n\n"
            "Everything else in the file is left as it is, and the previous file is kept "
            "as a .bak."
        )

    def remove(self) -> None:
        """Delete a section he asked to delete: confirmed, then staged like any edit."""
        if self.module is None:
            return
        answer = QMessageBox.question(
            self,
            "Remove a module",
            self.remove_message(),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self._remove_staged()

    def _remove_staged(self) -> None:
        name = self.module
        if name is None:
            return
        try:
            self.session.plan_remove_module(name)
        except (KeyError, ValueError) as error:
            self.status.setText(str(error))
            return
        self.pending = ("remove", name)
        self.status.setText(
            f"Staged: remove [module/{name}] and its {len(self.rows)} options from the file."
        )
        self.edited.emit()

    def _select(self, row: int) -> None:
        if self._loading or row < 0:
            return
        name = self.list.item(row).text().split()[0]
        if name == self.module:
            return
        if self.staged_count():
            self._loading = True
            names = self.session.modules()
            self.list.setCurrentRow(names.index(self.module) if self.module in names else 0)
            self._loading = False
            self.status.setText(
                f"Staged changes belong to [module/{self.module}]. Apply or discard them "
                "before switching modules, so they cannot land in the wrong section."
            )
            return
        self.module = name
        self._load_options()
