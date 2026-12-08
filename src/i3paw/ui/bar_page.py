"""The i3bar editor: the bar's own keys, and its 11 colour states.

Every key here is matched and written inside a bar block only, so the same
word at the top level is left alone. A key the config does not have yet is
added inside the block rather than at the end of the file.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..schema.bar import GROUPS as BAR_GROUPS
from ..schema.i3 import BAR_COLOURS
from ..schema.model import COLOR, Setting
from .editors import ColourButton, SettingRow


class _ColourRow(QFrame):
    edited = Signal()

    def __init__(self, setting: Setting, fields: tuple[str, ...], present: bool) -> None:
        super().__init__()
        self.setting = setting
        self.fields = fields
        self.present = present
        self.buttons: dict[str, ColourButton] = {}
        self._initial = ""

    def build(self, value: str) -> "_ColourRow":
        parts = value.split()
        self._initial = " ".join(parts)
        for index, field in enumerate(self.fields):
            button = ColourButton(parts[index] if index < len(parts) else "")
            button.setToolTip(f"{self.setting.name} {field}")
            button.changed.connect(lambda *_a: self.edited.emit())
            self.buttons[field] = button
        return self

    def value(self) -> str:
        return " ".join(button.value() for button in self.buttons.values())


class BarPage(QWidget):
    edited = Signal()

    def __init__(self, session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.rows: list[SettingRow] = []
        self.colour_rows: list[_ColourRow] = []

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

        title = QLabel("i3bar")
        title.setObjectName("pageTitle")
        box.addWidget(title)
        blurb = QLabel(
            "The bar block: what draws it, what fills it, where it sits, and its colours. "
            "Keys your config does not have yet are added inside the bar block, and a "
            "config with no bar block at all gets one, with a colours section if you set "
            "a colour."
        )
        blurb.setObjectName("pageBlurb")
        blurb.setWordWrap(True)
        box.addWidget(blurb)

        for group in BAR_GROUPS:
            box.addSpacing(10)
            heading = QLabel(group.name)
            heading.setObjectName("sectionTitle")
            box.addWidget(heading)
            for setting in group.settings:
                row = SettingRow(setting, session.value(setting))
                row.edited.connect(lambda *_a: self.edited.emit())
                self.rows.append(row)
                box.addWidget(row)

        box.addSpacing(12)
        heading = QLabel("Colours")
        heading.setObjectName("sectionTitle")
        box.addWidget(heading)
        box.addWidget(self._colour_table())

        box.addStretch(1)
        scroll.setWidget(inner)

    def _colour_table(self) -> QWidget:
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(12, 4, 12, 4)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)

        for row, (name, label, fields) in enumerate(BAR_COLOURS):
            setting = Setting(name, label, "Colours", COLOR, block=("bar", "colors"),
                              colors=len(fields))
            current = self.session.value(setting)
            colour_row = _ColourRow(setting, fields, current is not None).build(current or "")
            colour_row.edited.connect(lambda *_a: self.edited.emit())
            self.colour_rows.append(colour_row)

            name_label = QLabel(label)
            name_label.setMinimumWidth(160)
            grid.addWidget(name_label, row, 0)
            column = 1
            for field, button in colour_row.buttons.items():
                field_label = QLabel(field)
                field_label.setEnabled(False)
                grid.addWidget(field_label, row, column)
                column += 1
                grid.addWidget(button, row, column)
                column += 1
            if current is None:
                note = QLabel("not in your config yet: setting it adds the line")
                grid.addWidget(note, row, column)
        grid.setColumnStretch(7, 1)
        return holder

    # -- staging ----------------------------------------------------------
    def changes(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for row in self.rows:
            value = row.value()
            if value is None or not row.is_staged():
                continue
            out[row.key()] = value
        return out

    def colours(self) -> list[tuple[Setting, str]]:
        out: list[tuple[Setting, str]] = []
        for row in self.colour_rows:
            value = " ".join(row.value().split())
            # An empty row is not a change; a row the file does not have yet is,
            # as soon as it has a value, because the plan adds the line.
            if not value or value == row._initial:
                continue
            out.append((row.setting, value))
        return out

    def mark_clean(self) -> None:
        for row in self.rows:
            row.mark_clean()
