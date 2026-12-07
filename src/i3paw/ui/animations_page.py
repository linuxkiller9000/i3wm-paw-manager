"""Animations: a script per trigger, built from picom's own presets.

picom 13 lets one animation script carry several triggers and an optional list
of triggers it suppresses while it runs. The preset decides which extra options
mean anything, so the form only shows those.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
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

from ..schema import picom as schema


class AnimationsPage(QWidget):
    edited = Signal()

    def __init__(self, session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.scripts: list[dict] = [
            {
                "triggers": list(script.get("triggers", [])),
                "suppressions": list(script.get("suppressions", [])),
                "preset": script.get("preset", ""),
                "direction": script.get("direction", ""),
                "duration": script.get("duration", ""),
                "scale": script.get("scale", ""),
            }
            for script in session.animations()
        ]
        self._initial = [dict(script, triggers=list(script["triggers"]),
                              suppressions=list(script["suppressions"])) for script in self.scripts]
        self.trigger_boxes: dict[str, QCheckBox] = {}
        self.suppress_boxes: dict[str, QCheckBox] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Animations")
        title.setObjectName("pageTitle")
        outer.addWidget(title)
        blurb = QLabel(
            "One script per group of triggers, built from picom's presets. picom 13 marks the "
            "size and position triggers as experimental: they also fire when you drag or resize "
            "a window yourself."
        )
        blurb.setObjectName("pageBlurb")
        blurb.setWordWrap(True)
        outer.addWidget(blurb)

        body = QHBoxLayout()
        body.setContentsMargins(20, 8, 20, 16)
        body.setSpacing(16)
        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.setMinimumWidth(260)
        self.list.currentRowChanged.connect(self._select)
        left.addWidget(self.list, 1)
        buttons = QHBoxLayout()
        add = QPushButton("Add animation")
        add.clicked.connect(self._add)
        remove = QPushButton("Remove")
        remove.clicked.connect(self._remove)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        left.addLayout(buttons)
        body.addLayout(left, 1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.panel = QWidget()
        self.panel_box = QVBoxLayout(self.panel)
        self.panel_box.setContentsMargins(0, 0, 0, 0)
        scroll.setWidget(self.panel)
        body.addWidget(scroll, 2)
        outer.addLayout(body, 1)

        self._fill_list()
        if self.scripts:
            self.list.setCurrentRow(0)

    @staticmethod
    def _label(script: dict) -> str:
        triggers = ", ".join(script.get("triggers", [])) or "no trigger"
        return f"{triggers} -> {script.get('preset') or 'no preset'}"

    def _fill_list(self) -> None:
        current = self.list.currentRow()
        self.list.blockSignals(True)
        self.list.clear()
        for script in self.scripts:
            self.list.addItem(QListWidgetItem(self._label(script)))
        self.list.blockSignals(False)
        if self.scripts:
            self.list.setCurrentRow(min(max(current, 0), len(self.scripts) - 1))

    def _current(self) -> dict | None:
        row = self.list.currentRow()
        if row < 0 or row >= len(self.scripts):
            return None
        return self.scripts[row]

    def _add(self) -> None:
        self.scripts.append({"triggers": [], "suppressions": [], "preset": "slide-in",
                             "direction": "up", "duration": "0.2", "scale": "0.9"})
        self._fill_list()
        self.list.setCurrentRow(len(self.scripts) - 1)
        self.edited.emit()

    def _remove(self) -> None:
        row = self.list.currentRow()
        if row < 0:
            return
        del self.scripts[row]
        self._fill_list()
        self.edited.emit()

    def _select(self, row: int) -> None:
        while self.panel_box.count():
            item = self.panel_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.trigger_boxes = {}
        self.suppress_boxes = {}
        script = self._current()
        if script is None:
            return

        heading = QLabel("Runs when")
        heading.setObjectName("sectionTitle")
        self.panel_box.addWidget(heading)
        self.panel_box.addWidget(self._trigger_grid(script))

        heading = QLabel("Preset")
        heading.setObjectName("sectionTitle")
        self.panel_box.addWidget(heading)
        self.preset = QComboBox()
        self.preset.addItems(list(schema.ANIMATION_PRESETS))
        self.preset.setCurrentText(script.get("preset") or schema.ANIMATION_PRESETS[0])
        self.preset.currentTextChanged.connect(self._preset_changed)
        self.panel_box.addWidget(self.preset)

        self.option_box = QGridLayout()
        holder = QWidget()
        holder.setLayout(self.option_box)
        self.panel_box.addWidget(holder)
        self._fill_options(script)

        heading = QLabel("Suppress while running")
        heading.setObjectName("sectionTitle")
        self.panel_box.addWidget(heading)
        self.panel_box.addWidget(self._suppress_grid(script))
        self.panel_box.addStretch(1)

    def _trigger_grid(self, script: dict) -> QWidget:
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 0, 0, 0)
        for index, trigger in enumerate(schema.ANIMATION_TRIGGERS):
            box = QCheckBox(trigger)
            box.setChecked(trigger in script.get("triggers", []))
            box.setToolTip(schema.TRIGGER_HELP.get(trigger, ""))
            box.toggled.connect(lambda *_a: self._store())
            self.trigger_boxes[trigger] = box
            grid.addWidget(box, index // 3, index % 3)
        return holder

    def _suppress_grid(self, script: dict) -> QWidget:
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 0, 0, 0)
        for index, trigger in enumerate(schema.ANIMATION_TRIGGERS):
            box = QCheckBox(trigger)
            box.setChecked(trigger in script.get("suppressions", []))
            box.toggled.connect(lambda *_a: self._store())
            self.suppress_boxes[trigger] = box
            grid.addWidget(box, index // 3, index % 3)
        return holder

    def _fill_options(self, script: dict) -> None:
        while self.option_box.count():
            item = self.option_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.fields: dict[str, QWidget] = {}
        preset = self.preset.currentText()
        row = 0
        for option in schema.PRESET_OPTIONS.get(preset, ()):
            label = QLabel(option)
            label.setMinimumWidth(90)
            self.option_box.addWidget(label, row, 0)
            if option == "direction":
                field = QComboBox()
                field.addItems(list(schema.DIRECTIONS))
                field.setCurrentText(script.get("direction") or schema.DIRECTIONS[0])
                field.currentTextChanged.connect(lambda *_a: self._store())
            else:
                field = QLineEdit(script.get(option, ""))
                field.setPlaceholderText("seconds" if option == "duration" else "factor")
                field.textChanged.connect(lambda *_a: self._store())
            self.option_box.addWidget(field, row, 1)
            self.fields[option] = field
            row += 1

    def _preset_changed(self, _name: str) -> None:
        script = self._current()
        if script is not None:
            self._fill_options(script)
        self._store()

    def _store(self) -> None:
        script = self._current()
        if script is None:
            return
        script["triggers"] = [t for t, box in self.trigger_boxes.items() if box.isChecked()]
        script["suppressions"] = [t for t, box in self.suppress_boxes.items() if box.isChecked()]
        script["preset"] = self.preset.currentText()
        for option, field in getattr(self, "fields", {}).items():
            value = field.currentText() if isinstance(field, QComboBox) else field.text().strip()
            script[option] = value
        self._fill_list()
        self.edited.emit()

    # -- staging ----------------------------------------------------------
    def changes(self) -> list[dict]:
        return [dict(script) for script in self.scripts]

    def summary(self) -> str:
        return f"{len(self.scripts)} animation{'s' if len(self.scripts) != 1 else ''}"

    def is_staged(self) -> bool:
        return self.scripts != self._initial

    def mark_clean(self) -> None:
        self._initial = [dict(script, triggers=list(script["triggers"]),
                              suppressions=list(script["suppressions"])) for script in self.scripts]
