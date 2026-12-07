"""Typed editors for schema settings, and the row that hosts them."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QColorDialog,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QWidget,
)

from ..schema.model import BOOL, COLOR, ENUM, FLOAT, INT, MODIFIER, SIZE, Setting

UNSET = "(not set)"

MODIFIERS = ("Mod1", "Mod2", "Mod3", "Mod4", "Mod5", "Shift", "Control")


class ColourButton(QPushButton):
    """A small swatch that opens a colour picker and keeps the hex value."""

    changed = Signal(str)

    def __init__(self, value: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(78, 22)
        self.setCursor(Qt.PointingHandCursor)
        self._value = value
        self._paint()
        self.clicked.connect(self._pick)

    def _paint(self) -> None:
        colour = self._value if self._value.startswith("#") else ""
        self.setText(colour or "none")
        background = colour if colour and QColor(colour).isValid() else "#313244"
        foreground = "#11111b" if QColor(background).lightness() > 140 else "#cdd6f4"
        self.setStyleSheet(
            f"QPushButton {{ background: {background}; color: {foreground};"
            f" border: 1px solid #45475a; border-radius: 4px; font-size: 11px; }}"
        )

    def _pick(self) -> None:
        initial = QColor(self._value) if self._value.startswith("#") else QColor("#1e1e2e")
        chosen = QColorDialog.getColor(initial, self, "Pick a colour")
        if chosen.isValid():
            self.set_value(chosen.name())

    def value(self) -> str:
        return self._value

    def set_value(self, value: str) -> None:
        """A value picked in the dialog: painted and announced."""
        if value == self._value:
            return
        self._value = value
        self._paint()
        self.changed.emit(value)

    def set_text_value(self, value: str) -> None:
        """Accept a value typed elsewhere (for example from the config file)."""
        self._value = value
        self._paint()


def _decimals(value: str | None) -> int:
    """Show a number with as many decimals as it was written with, 2 to 6."""
    if value and "." in value:
        return max(2, min(6, len(value.split(".", 1)[1].strip())))
    return 2


class SettingRow(QFrame):
    """One setting: its label, its control, and whether it is staged."""

    edited = Signal(str, str)  # setting key, new value

    def __init__(self, setting: Setting, value: str | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setting = setting
        self._key = f"{setting.name}:{setting.subkey}" if setting.subkey else setting.name
        self._initial = value
        self._touched = False
        self._loading = True

        self.setObjectName("settingRow")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(12)

        text = QLabel(setting.label)
        text.setMinimumWidth(220)
        text.setToolTip(setting.help or setting.name)
        if not setting.editable:
            text.setEnabled(False)
            text.setToolTip(setting.reason)
        layout.addWidget(text)

        self.control = self._build(setting, value)
        self.control.setMaximumWidth(460)
        if isinstance(self.control, ColourButton):
            # A swatch stays a swatch; only the fields stretch.
            layout.addWidget(self.control)
            layout.addStretch(1)
        else:
            layout.addWidget(self.control, 1)

        self.badge = QLabel("")
        self.badge.setObjectName("badgeLabel")
        self.badge.setVisible(False)
        layout.addWidget(self.badge)

        self.state = QLabel("")
        self.state.setFixedWidth(14)
        self.state.setStyleSheet("color: #f9e2af;")
        layout.addWidget(self.state)

        self._loading = False

    # -- controls ---------------------------------------------------------
    def _build(self, setting: Setting, value: str | None) -> QWidget:
        if not setting.editable:
            label = QLabel(value or setting.reason)
            label.setEnabled(False)
            return label
        if setting.kind == ENUM:
            combo = QComboBox()
            combo.addItem(UNSET)
            combo.addItems(list(setting.values))
            self._select(combo, value)
            combo.currentTextChanged.connect(self._emit)
            return combo
        if setting.kind == BOOL:
            combo = QComboBox()
            combo.addItems([UNSET, "yes", "no"])
            if value and value not in ("yes", "no"):
                # polybar and dunst also take true/false/1/0. Keep whatever the
                # file says selectable rather than showing it as not set.
                combo.addItem(value)
            self._select(combo, value)
            combo.currentTextChanged.connect(self._emit)
            return combo
        if setting.kind == MODIFIER:
            combo = QComboBox()
            combo.addItems([UNSET, "none", *MODIFIERS])
            self._select(combo, value)
            combo.currentTextChanged.connect(self._emit)
            return combo
        if setting.kind == INT:
            spin = QSpinBox()
            spin.setRange(
                setting.minimum if setting.minimum is not None else 0,
                setting.maximum if setting.maximum is not None else 100000,
            )
            spin.setSuffix(setting.unit)
            if value:
                try:
                    spin.setValue(int(value.split()[0]))
                except (ValueError, IndexError):
                    pass
            spin.valueChanged.connect(self._emit)
            return spin
        if setting.kind == FLOAT:
            spin = QDoubleSpinBox()
            spin.setDecimals(_decimals(value))
            spin.setSingleStep(0.05)
            spin.setRange(
                float(setting.minimum) if setting.minimum is not None else 0.0,
                float(setting.maximum) if setting.maximum is not None else 100000.0,
            )
            if setting.unit:
                spin.setSuffix(setting.unit)
            if value:
                try:
                    spin.setValue(float(value))
                except ValueError:
                    pass
            spin.valueChanged.connect(self._emit)
            return spin
        if setting.kind == SIZE:
            holder = QWidget()
            row = QHBoxLayout(holder)
            row.setContentsMargins(0, 0, 0, 0)
            width, height = self._split_size(value)
            self._w = QSpinBox()
            self._w.setRange(-1, 20000)
            self._w.setValue(width)
            self._h = QSpinBox()
            self._h.setRange(-1, 20000)
            self._h.setValue(height)
            self._w.valueChanged.connect(self._emit)
            self._h.valueChanged.connect(self._emit)
            row.addWidget(self._w)
            row.addWidget(QLabel("x"))
            row.addWidget(self._h)
            row.addStretch(1)
            return holder
        if setting.kind == COLOR:
            button = ColourButton(value or "")
            button.changed.connect(lambda _v: self._emit())
            button.clicked.connect(lambda: None)
            return button

        field = QLineEdit(value or "")
        field.setPlaceholderText(setting.help or "")
        field.textChanged.connect(self._emit)
        return field

    @staticmethod
    def _split_size(value: str | None) -> tuple[int, int]:
        if not value:
            return (0, 0)
        parts = value.lower().replace(" ", "").split("x")
        try:
            return (int(parts[0]), int(parts[1]))
        except (ValueError, IndexError):
            return (0, 0)

    @staticmethod
    def _select(combo: QComboBox, value: str | None) -> None:
        if not value:
            combo.setCurrentIndex(0)
            return
        index = combo.findText(value)
        combo.setCurrentIndex(index if index >= 0 else 0)

    # -- value ------------------------------------------------------------
    def value(self) -> str | None:
        if not self.setting.editable:
            return None
        if isinstance(self.control, QComboBox):
            text = self.control.currentText()
            return None if text == UNSET else text
        if isinstance(self.control, QSpinBox):
            return str(self.control.value())
        if isinstance(self.control, QDoubleSpinBox):
            return f"{self.control.value():g}"
        if isinstance(self.control, QLineEdit):
            return self.control.text().strip() or None
        if isinstance(self.control, ColourButton):
            return self.control.value() or None
        # size holder
        return f"{self._w.value()} x {self._h.value()}"

    def _emit(self, *_args) -> None:
        if self._loading:
            return
        self._touched = True
        staged = self.value() != self._initial
        self.state.setText("●" if staged else "")
        self.setProperty("staged", staged)
        self.style().unpolish(self)
        self.style().polish(self)
        self.edited.emit(self._key, self.value() or "")

    def key(self) -> str:
        return self._key

    def set_badge(self, text: str) -> None:
        """A quiet note beside the row, for a value that came from somewhere else."""
        self.badge.setText(text)
        self.badge.setVisible(bool(text))

    def is_staged(self) -> bool:
        """Only a control the user actually touched counts as a change.

        A spin box or a size row shows a number even when the directive is not
        in the file at all, so comparing the control's value to None would make
        every unset setting look edited.
        """
        return self._touched and self.value() != self._initial

    def initial(self) -> str | None:
        return self._initial

    def mark_clean(self) -> None:
        self._initial = self.value()
        self._touched = False
        self.state.setText("")
        self.setProperty("staged", False)
        self.style().unpolish(self)
        self.style().polish(self)
