"""The polybar bar editor: one [bar/name] section, every key it takes.

Rows come from the schema, so a key polybar does not have cannot be typed in
here. Values are read through ``inherit``; a row whose value lives in another
bar says so, because typing over it writes an override into the bar selected
above, not into the bar the value came from.

The three module lists and the fonts get their own rows: a module list is a
list of module names that must each have a section, and a font is three things
in one string (family, descriptors, pixel offset), which is not something to
ask anyone to type.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..schema import polybar as schema
from .editors import SettingRow

PLACEMENT_KEYS = ("modules-left", "modules-center", "modules-right")


class FontRow(QFrame):
    """One font-n: family, its other descriptors, its size, its offset."""

    edited = Signal()

    def __init__(self, setting, value: str | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setting = setting
        self._initial = value
        self._touched = False
        self._loading = True
        self.setObjectName("settingRow")

        family, rest, offset = schema.font_parts(value or "")
        size = schema.font_size(rest)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(8)

        label = QLabel(setting.label)
        label.setMinimumWidth(220)
        label.setToolTip("Family:size=N;offset. font-0 is the primary font.")
        layout.addWidget(label)

        self.family = QLineEdit(family)
        self.family.setPlaceholderText("(not set)")
        layout.addWidget(self.family, 2)

        self.size = QSpinBox()
        self.size.setRange(0, 200)
        self.size.setSuffix(" pt")
        self.size.setToolTip("0 leaves the size out of the string")
        try:
            self.size.setValue(int(size))
        except ValueError:
            self.size.setValue(0)
        layout.addWidget(self.size)

        self.offset = QSpinBox()
        self.offset.setRange(-40, 40)
        self.offset.setSuffix(" px")
        self.offset.setToolTip("Vertical offset; 0 writes no offset")
        try:
            self.offset.setValue(int(offset))
        except ValueError:
            self.offset.setValue(0)
        layout.addWidget(self.offset)

        self.extra = QLineEdit(schema.font_set_size(rest, ""))
        self.extra.setPlaceholderText("none")
        self.extra.setToolTip("The rest of the descriptor list, kept verbatim")
        layout.addWidget(self.extra, 1)

        self.badge = QLabel("")
        self.badge.setObjectName("badgeLabel")
        self.badge.setVisible(False)
        layout.addWidget(self.badge)

        self.state = QLabel("")
        self.state.setFixedWidth(14)
        self.state.setStyleSheet("color: #f9e2af;")
        layout.addWidget(self.state)

        self.family.textChanged.connect(self._emit)
        self.extra.textChanged.connect(self._emit)
        self.size.valueChanged.connect(self._emit)
        self.offset.valueChanged.connect(self._emit)
        self._loading = False

    def value(self) -> str:
        descriptors = self.extra.text().strip()
        if self.size.value():
            descriptors = schema.font_set_size(descriptors, str(self.size.value()))
        return schema.font_value(self.family.text(), descriptors, str(self.offset.value()))

    def is_staged(self) -> bool:
        return self._touched and self.value() != self._initial

    def set_badge(self, text: str) -> None:
        self.badge.setText(text)
        self.badge.setVisible(bool(text))

    def _emit(self, *_args) -> None:
        if self._loading:
            return
        self._touched = True
        staged = self.is_staged()
        self.state.setText("●" if staged else "")
        self.setProperty("staged", staged)
        self.style().unpolish(self)
        self.style().polish(self)
        self.edited.emit()


class ModuleList(QFrame):
    """modules-left/center/right: which modules sit there, in order."""

    edited = Signal()

    def __init__(
        self,
        setting,
        assigned: list[str],
        available: list[str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setting = setting
        self._initial = " ".join(assigned)
        self._touched = False
        self.setObjectName("settingRow")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(8)

        label = QLabel(setting.label)
        label.setMinimumWidth(220)
        label.setToolTip("Module names, in the order they are drawn.")
        layout.addWidget(label)

        self.assigned = QListWidget()
        self.assigned.setMaximumHeight(110)
        self.assigned.setMinimumWidth(240)
        for name in assigned:
            self.assigned.addItem(QListWidgetItem(name))
        layout.addWidget(self.assigned, 2)

        buttons = QVBoxLayout()
        buttons.setSpacing(4)
        self.choices = QComboBox()
        self.choices.setFixedWidth(150)
        self.choices.addItems(available or [""])
        self.add_button = QPushButton("Add")
        self.add_button.clicked.connect(self.add)
        self.remove_button = QPushButton("Remove")
        self.remove_button.clicked.connect(self.remove)
        self.up_button = QPushButton("Up")
        self.up_button.clicked.connect(lambda: self.move(-1))
        self.down_button = QPushButton("Down")
        self.down_button.clicked.connect(lambda: self.move(1))
        row = QHBoxLayout()
        row.setSpacing(4)
        for widget in (self.choices, self.add_button, self.remove_button):
            row.addWidget(widget)
        buttons.addLayout(row)
        row = QHBoxLayout()
        row.setSpacing(4)
        for widget in (self.up_button, self.down_button):
            widget.setFixedWidth(76)
            row.addWidget(widget)
        row.addStretch(1)
        buttons.addLayout(row)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.badge = QLabel("")
        self.badge.setObjectName("badgeLabel")
        self.badge.setVisible(False)
        layout.addWidget(self.badge)

        self.state = QLabel("")
        self.state.setFixedWidth(14)
        self.state.setStyleSheet("color: #f9e2af;")
        layout.addWidget(self.state)

    # -- editing ----------------------------------------------------------
    def names(self) -> list[str]:
        return [self.assigned.item(i).text() for i in range(self.assigned.count())]

    def value(self) -> str:
        return " ".join(self.names())

    def add(self) -> None:
        name = self.choices.currentText().strip()
        if not name or name in self.names():
            return
        self.assigned.addItem(QListWidgetItem(name))
        self._emit()

    def remove(self) -> None:
        row = self.assigned.currentRow()
        if row >= 0:
            self.assigned.takeItem(row)
            self._emit()

    def move(self, step: int) -> None:
        row = self.assigned.currentRow()
        target = row + step
        if row < 0 or not 0 <= target < self.assigned.count():
            return
        item = self.assigned.takeItem(row)
        self.assigned.insertItem(target, item)
        self.assigned.setCurrentRow(target)
        self._emit()

    def is_staged(self) -> bool:
        return self._touched and self.value() != self._initial

    def set_badge(self, text: str) -> None:
        self.badge.setText(text)
        self.badge.setVisible(bool(text))

    def _emit(self) -> None:
        self._touched = True
        staged = self.is_staged()
        self.state.setText("●" if staged else "")
        self.setProperty("staged", staged)
        self.style().unpolish(self)
        self.style().polish(self)
        self.edited.emit()


class PolybarBarPage(QWidget):
    """One [bar/name] section at a time, every key it takes."""

    edited = Signal()

    def __init__(self, session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.bar: str | None = None
        self.rows: dict[str, object] = {}
        self._loading = True

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 12, 18, 12)
        outer.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(QLabel("Bar"))
        self.bar_combo = QComboBox()
        self.bar_combo.setMinimumWidth(200)
        head.addWidget(self.bar_combo)
        self.chain_label = QLabel("")
        self.chain_label.setObjectName("pathLabel")
        head.addWidget(self.chain_label, 1)
        outer.addLayout(head)

        self.note_label = QLabel("")
        self.note_label.setObjectName("pageBlurb")
        self.note_label.setWordWrap(True)
        outer.addWidget(self.note_label)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.body = QWidget()
        self.column = QVBoxLayout(self.body)
        self.column.setContentsMargins(0, 0, 8, 0)
        self.column.setSpacing(0)
        self.scroll.setWidget(self.body)
        outer.addWidget(self.scroll, 1)

        self.bar_combo.currentIndexChanged.connect(self._switch)
        self._loading = False
        self.reload()

    # -- loading ----------------------------------------------------------
    def reload(self) -> None:
        self._loading = True
        bars = self.session.bars()
        self.bar_combo.clear()
        self.bar_combo.addItems(bars)
        if self.bar not in bars:
            self.bar = bars[0] if bars else None
        if self.bar:
            self.bar_combo.setCurrentText(self.bar)

        while self.column.count():
            item = self.column.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.rows = {}

        if self.bar is None:
            self.chain_label.setText("")
            self.note_label.setText("This file has no [bar/...] section to edit.")
            self._loading = False
            return

        parent = self.session.raw(self.bar, "inherit")
        self.chain_label.setText(f"inherits {parent}" if parent else "no inherit")
        self.note_label.setText(
            "Values are read through inherit. A row marked with the bar it came from is "
            "showing an inherited value; typing there writes the key into "
            f"[{self.bar}] and leaves the parent alone."
        )

        available = self.available_modules()
        for group in schema.GROUPS:
            frame = QWidget()
            column = QVBoxLayout(frame)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(0)
            title = QLabel(group.name)
            title.setObjectName("sectionTitle")
            column.addWidget(title)
            blurb = QLabel(group.blurb)
            blurb.setObjectName("pageBlurb")
            blurb.setWordWrap(True)
            column.addWidget(blurb)
            for setting in group.settings:
                widget = self._make_row(setting, available)
                self.rows[setting.name] = widget
                widget.edited.connect(self._staged)
                column.addWidget(widget)
            self.column.addWidget(frame)

        self.column.addStretch(1)
        self._loading = False

    def available_modules(self) -> list[str]:
        """Every name a module list could hold.

        The sections in the file, plus the names the three lists already use:
        an internal module such as i3 or xworkspaces needs no section of its
        own, and removing it must not put it out of reach.
        """
        names = set(self.session.modules())
        for key in PLACEMENT_KEYS:
            names.update(self.session.module_list(key, self.bar))
        return sorted(names)

    def _make_row(self, setting, available: list[str]):
        value = self.session.value(setting, self.bar)
        if setting.name in PLACEMENT_KEYS:
            widget = ModuleList(setting, self.session.module_list(setting.name, self.bar), available)
        elif setting.name.startswith("font-"):
            widget = FontRow(setting, value)
        else:
            widget = SettingRow(setting, value)
        source = self.session.source(setting, self.bar)
        if source is not None and source != self.bar:
            widget.set_badge(f"from {source}")
        return widget

    # -- staging ----------------------------------------------------------
    def _staged(self, *_args) -> None:
        self.note_label.setText("")
        self.edited.emit()

    def changes(self) -> dict[str, str]:
        if self._loading or self.bar is None:
            return {}
        staged: dict[str, str] = {}
        for key, widget in self.rows.items():
            if widget.is_staged():
                value = widget.value()
                staged[key] = "" if value is None else value
        return staged

    def is_staged(self) -> bool:
        return bool(self.changes())

    def summary(self) -> str:
        changes = self.changes()
        return f"{len(changes)} bar key{'s' if len(changes) != 1 else ''}"

    def plan(self) -> list:
        changes = self.changes()
        if not changes:
            return []
        edit = self.session.plan_options(changes, self.bar)
        return [edit] if edit is not None else []

    def _switch(self, index: int) -> None:
        if self._loading:
            return
        bars = self.session.bars()
        if not 0 <= index < len(bars):
            return
        target = bars[index]
        if target == self.bar:
            return
        if self.changes():
            self._loading = True
            self.bar_combo.setCurrentText(self.bar or "")
            self._loading = False
            self.note_label.setText(
                f"Staged changes belong to {self.bar}. Apply or discard them before "
                "switching bars, so they cannot land in the wrong one."
            )
            return
        self.bar = target
        self.reload()
