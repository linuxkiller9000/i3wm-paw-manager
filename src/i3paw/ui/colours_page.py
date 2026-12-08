"""Window border and i3bar colours: 7 client classes, 11 bar states.

Each class is one line in the config with several colour values on it, so the
page rebuilds the whole argument string from its fields and plans the line as
one edit. The client classes all share the same five fields, so they get a
table with one header; the bar states do not, so each of those rows names its
own fields.

A colour the file does not have can still be set: the line is added inside the
section it belongs to, and the section is created when it is missing. Adding a
bar colour outside a bar block would be ignored by i3, which is why the plan
creates the block rather than appending the line at the end.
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

from ..schema.i3 import BAR_COLOURS, CLIENT_COLOURS
from ..schema.model import COLOR, Setting
from .editors import ColourButton


class _ColourLine(QFrame):
    """One directive: a label and one swatch per colour on the line."""

    edited = Signal()

    def __init__(self, setting: Setting, fields: tuple[str, ...], present: bool) -> None:
        super().__init__()
        self.setting = setting
        self.fields = fields
        self.present = present
        self.buttons: dict[str, ColourButton] = {}
        self._current = ""
        self._initial = ""

    def attach(self, layout: QGridLayout, row: int, column: int = 0) -> None:
        """Place the label and the swatches, starting at a given grid column.

        ``client.background`` carries a single value, and it is a background
        colour, so it sits under the background column instead of the first one.
        """
        label = QLabel(self.setting.label)
        label.setMinimumWidth(160)
        layout.addWidget(label, row, column)

        for index, button in enumerate(self.buttons.values()):
            layout.addWidget(button, row, column + 1 + index)

    def build(self, value: str) -> "_ColourLine":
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


class ColoursPage(QWidget):
    edited = Signal()

    def __init__(self, session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.lines: list[_ColourLine] = []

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

        title = QLabel("Colours")
        title.setObjectName("pageTitle")
        box.addWidget(title)
        blurb = QLabel(
            "Window border classes and i3bar colours. i3 takes no inline comments, "
            "so these lines are colour values only."
        )
        blurb.setObjectName("pageBlurb")
        blurb.setWordWrap(True)
        box.addWidget(blurb)

        box.addSpacing(12)
        box.addWidget(self._section("Window borders"))
        box.addWidget(self._client_table())
        box.addSpacing(18)
        box.addWidget(self._section("i3bar"))
        box.addWidget(self._bar_table())

        box.addStretch(1)
        scroll.setWidget(inner)

    @staticmethod
    def _section(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("sectionTitle")
        return label

    def _line(self, name: str, label: str, fields: tuple[str, ...], block: tuple[str, ...] = ()) -> _ColourLine:
        setting = Setting(name, label, "Colours", COLOR, block=block, colors=len(fields))
        current = self.session.value(setting)
        line = _ColourLine(setting, fields, current is not None).build(current or "")
        line.edited.connect(lambda *_a: self.edited.emit())
        self.lines.append(line)
        return line

    def _client_table(self) -> QWidget:
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(12, 4, 12, 4)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)

        grid.addWidget(self._header("Class"), 0, 0)
        for column, field in enumerate(CLIENT_COLOURS[1][2], start=1):
            grid.addWidget(self._header(field), 0, column)

        header = CLIENT_COLOURS[1][2]
        for row, (name, label, fields) in enumerate(CLIENT_COLOURS, start=1):
            line = self._line(name, label, fields)
            offset = header.index(fields[0]) + 1 if fields[0] in header else 1
            line.attach(grid, row, 0)
            for index, button in enumerate(line.buttons.values()):
                grid.removeWidget(button)
                grid.addWidget(button, row, offset + index)
        grid.setColumnStretch(len(CLIENT_COLOURS[1][2]) + 1, 1)
        return holder

    def _bar_table(self) -> QWidget:
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(12, 4, 12, 4)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)

        for row, (name, label, fields) in enumerate(BAR_COLOURS):
            line = self._line(name, label, fields, block=("bar", "colors"))
            column = 1
            grid.addWidget(self._class_label(line), row, 0)
            for field, button in line.buttons.items():
                grid.addWidget(self._field_label(field), row, column)
                column += 1
                grid.addWidget(button, row, column)
                column += 1
            if not line.present:
                note = QLabel("not in your config yet: setting it adds the line")
                grid.addWidget(note, row, column)
        grid.setColumnStretch(7, 1)
        return holder

    @staticmethod
    def _class_label(line: _ColourLine) -> QLabel:
        label = QLabel(line.setting.label)
        label.setMinimumWidth(160)
        return label

    @staticmethod
    def _field_label(field: str) -> QLabel:
        label = QLabel(field)
        label.setEnabled(False)
        return label

    @staticmethod
    def _header(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet("color: #7f849c; font-size: 11px;")
        return label

    def colours(self) -> list[tuple[Setting, str]]:
        out: list[tuple[Setting, str]] = []
        for line in self.lines:
            value = " ".join(line.value().split())
            # An empty line is not a change; a colour the file does not have yet
            # is, as soon as it has a value, because the plan adds the line.
            if not value or value == line._initial:
                continue
            out.append((line.setting, value))
        return out
