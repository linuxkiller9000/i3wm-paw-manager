"""The picom settings form: eight groups, one row per option picom documents.

Rows come from the schema, so a key picom does not have cannot be typed in
here. Options whose value is a list of conditions get a button that opens the
same condition builder the rules page uses.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..schema import conditions
from ..schema import picom as schema
from ..schema.model import Setting
from .condition_editor import ConditionEditor
from .editors import SettingRow


class ConditionListDialog(QDialog):
    """A list of conditions, each built rather than typed."""

    def __init__(self, key: str, items: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self.setWindowTitle(f"{key}: conditions")
        self.resize(880, 560)
        outer = QVBoxLayout(self)

        blurb = QLabel(
            "Each entry is one window condition. picom accepts the list as it stands, "
            "so an entry it cannot parse stops it from starting."
        )
        blurb.setWordWrap(True)
        outer.addWidget(blurb)

        body = QHBoxLayout()
        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.setMinimumWidth(320)
        left.addWidget(self.list, 1)
        buttons = QHBoxLayout()
        add = QPushButton("Add")
        add.clicked.connect(self._add)
        remove = QPushButton("Remove")
        remove.clicked.connect(self._remove)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        left.addLayout(buttons)
        body.addLayout(left, 1)

        right = QVBoxLayout()
        right.addWidget(QLabel("The selected condition"))
        self.editor = ConditionEditor()
        self.editor.changed.connect(self._store)
        right.addWidget(self.editor)
        right.addStretch(1)
        body.addLayout(right, 2)
        outer.addLayout(body, 1)

        box = QDialogButtonBox()
        box.addButton("Done", QDialogButtonBox.AcceptRole)
        box.addButton("Cancel", QDialogButtonBox.RejectRole)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        outer.addWidget(box)

        for item in items:
            self._append(item)
        if self.list.count():
            self.list.setCurrentRow(0)

        self.list.currentRowChanged.connect(self._load)

    def _append(self, text: str) -> None:
        item = QListWidgetItem(text or 'name = ""')
        item.setData(0x0100, text)
        self.list.addItem(item)

    def _add(self) -> None:
        self._append('name = ""')
        self.list.setCurrentRow(self.list.count() - 1)

    def _remove(self) -> None:
        row = self.list.currentRow()
        if row >= 0:
            self.list.takeItem(row)

    def _load(self, row: int) -> None:
        if row < 0:
            return
        text = self.list.item(row).data(0x0100) or ""
        try:
            node = conditions.parse(text)
        except conditions.ConditionError:
            node = conditions.Match("name", "=", text)
        self.editor.blockSignals(True)
        self.editor.set_node(node)
        self.editor.blockSignals(False)

    def _store(self) -> None:
        row = self.list.currentRow()
        if row < 0:
            return
        text = self.editor.text()
        item = self.list.item(row)
        item.setData(0x0100, text)
        item.setText(text)

    def items(self) -> list[str]:
        return [self.list.item(i).data(0x0100) or "" for i in range(self.list.count())]


class ListRow(QFrame):
    """A list-valued option: how many entries, and a way in."""

    edited = Signal()

    def __init__(self, setting: Setting, items: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setting = setting
        self.items = list(items)
        self._initial = list(items)
        self.setObjectName("settingRow")
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 6, 12, 6)
        row.setSpacing(12)

        label = QLabel(setting.label)
        label.setMinimumWidth(220)
        label.setToolTip(setting.help or setting.name)
        row.addWidget(label)

        self.summary = QLabel("")
        self.summary.setObjectName("listSummary")
        row.addWidget(self.summary, 1)

        edit = QPushButton("Edit conditions")
        edit.clicked.connect(self._edit)
        row.addWidget(edit)
        self._refresh()

    def _refresh(self) -> None:
        count = len(self.items)
        if not count:
            self.summary.setText("no conditions, so this applies to every window")
        else:
            self.summary.setText(f"{count} condition{'s' if count != 1 else ''}")

    def _edit(self) -> None:
        dialog = ConditionListDialog(self.setting.name, self.items, self)
        if dialog.exec() == QDialog.Accepted:
            self.items = dialog.items()
            self._refresh()
            self.edited.emit()

    def changed(self) -> bool:
        return self.items != self._initial

    def mark_clean(self) -> None:
        self._initial = list(self.items)


class PicomPage(QWidget):
    edited = Signal()

    def __init__(self, session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.rows: list[SettingRow] = []
        self.list_rows: list[ListRow] = []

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

        title = QLabel("picom")
        title.setObjectName("pageTitle")
        box.addWidget(title)
        blurb = QLabel(
            "Every option picom 13 reads from its config file, grouped the way its man page "
            "groups them. A key that is not in the file shows as unset and is only written "
            "when you set it."
        )
        blurb.setObjectName("pageBlurb")
        blurb.setWordWrap(True)
        box.addWidget(blurb)

        for group in schema.GROUPS:
            box.addSpacing(10)
            heading = QLabel(group.name)
            heading.setObjectName("sectionTitle")
            box.addWidget(heading)
            note = QLabel(group.blurb)
            note.setObjectName("sectionBlurb")
            note.setWordWrap(True)
            box.addWidget(note)
            for setting in group.settings:
                if setting.kind == "list":
                    row = ListRow(setting, session.list_items(setting.name))
                    row.edited.connect(lambda *_a: self.edited.emit())
                    self.list_rows.append(row)
                    box.addWidget(row)
                    continue
                if setting.kind == "block":
                    continue
                row = SettingRow(setting, session.value(setting))
                row.edited.connect(lambda *_a: self.edited.emit())
                self.rows.append(row)
                box.addWidget(row)

        box.addStretch(1)
        scroll.setWidget(inner)

    # -- staging ----------------------------------------------------------
    def changes(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for row in self.rows:
            value = row.value()
            if value is None or not row.is_staged():
                continue
            out[row.key()] = value
        return out

    def lists(self) -> dict[str, list[str]]:
        return {row.setting.name: row.items for row in self.list_rows if row.changed()}

    def mark_clean(self) -> None:
        for row in self.rows:
            row.mark_clean()
        for row in self.list_rows:
            row.mark_clean()
