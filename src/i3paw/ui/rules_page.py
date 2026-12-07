"""The window rules editor: a condition built from clauses, and what it sets.

Rules are matched in order and the last match wins for each option, so the list
order is part of the meaning. Each rule's condition goes through the same
builder as picom's exclude lists; the actions below it are the keys picom
accepts inside a rule group.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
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
from .condition_editor import ConditionEditor
from .editors import SettingRow


RULE_BY_KEY = {setting.name: setting for setting in schema.RULE_ACTIONS}


def _ui_text(setting, literal: str | None) -> str | None:
    if literal is None:
        return None
    text = literal.strip()
    if setting is not None and setting.kind == "bool":
        return "yes" if text == "true" else "no"
    if text.startswith('"') and text.endswith('"') and len(text) >= 2:
        return text[1:-1]
    return text


class RulesPage(QWidget):
    edited = Signal()

    def __init__(self, session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.rules: list[dict] = [
            {
                "match": rule.get("match", ""),
                "actions": {k: _ui_text(RULE_BY_KEY.get(k), v) for k, v in rule.get("actions", {}).items()},
                "extra": dict(rule.get("extra", {})),
            }
            for rule in session.rules()
        ]
        self._initial = [self._copy(rule) for rule in self.rules]
        self.rows: list[SettingRow] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        title = QLabel("Window rules")
        title.setObjectName("pageTitle")
        outer.addWidget(title)
        blurb = QLabel(
            "picom applies these in order and lets the last match win, so order matters. "
            "A rule with no condition applies to every window. Rules set here replace the "
            "rules list in the file; keys this page does not model are kept as they are."
        )
        blurb.setObjectName("pageBlurb")
        blurb.setWordWrap(True)
        outer.addWidget(blurb)

        body = QHBoxLayout()
        body.setContentsMargins(20, 8, 20, 16)
        body.setSpacing(16)

        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.setMinimumWidth(250)
        self.list.currentRowChanged.connect(self._select)
        left.addWidget(self.list, 1)
        buttons = QHBoxLayout()
        add = QPushButton("Add rule")
        add.clicked.connect(self._add)
        remove = QPushButton("Remove")
        remove.clicked.connect(self._remove)
        up = QPushButton("Move up")
        up.clicked.connect(lambda: self._move(-1))
        down = QPushButton("Move down")
        down.clicked.connect(lambda: self._move(1))
        for button in (add, remove, up, down):
            buttons.addWidget(button)
        buttons.addStretch(1)
        left.addLayout(buttons)
        body.addLayout(left, 1)

        right = QVBoxLayout()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.panel = QWidget()
        self.panel_box = QVBoxLayout(self.panel)
        self.panel_box.setContentsMargins(0, 0, 0, 0)
        self.panel_box.setSpacing(4)
        scroll.setWidget(self.panel)
        right.addWidget(scroll, 1)
        body.addLayout(right, 2)

        outer.addLayout(body, 1)

        self._fill_list()
        if self.rules:
            self.list.setCurrentRow(0)

    # -- list -------------------------------------------------------------
    @staticmethod
    def _copy(rule: dict) -> dict:
        return {
            "match": rule.get("match", ""),
            "actions": dict(rule.get("actions", {})),
            "extra": dict(rule.get("extra", {})),
        }

    @staticmethod
    def _label(rule: dict) -> str:
        match = rule.get("match") or ""
        actions = rule.get("actions") or {}
        count = len([v for v in actions.values() if v not in (None, "")])
        condition = match or "every window"
        return f"{condition}   ({count} setting{'s' if count != 1 else ''})"

    def _fill_list(self) -> None:
        current = self.list.currentRow()
        self.list.blockSignals(True)
        self.list.clear()
        for rule in self.rules:
            self.list.addItem(QListWidgetItem(self._label(rule)))
        if self.rules:
            self.list.setCurrentRow(min(max(current, 0), len(self.rules) - 1))
        self.list.blockSignals(False)
        if self.rules:
            self._select(self.list.currentRow())

    def _current(self) -> dict | None:
        row = self.list.currentRow()
        if row < 0 or row >= len(self.rules):
            return None
        return self.rules[row]

    def _add(self) -> None:
        self.rules.append({"match": "", "actions": {}, "extra": {}})
        self._fill_list()
        self.list.setCurrentRow(len(self.rules) - 1)
        self.edited.emit()

    def _remove(self) -> None:
        row = self.list.currentRow()
        if row < 0:
            return
        del self.rules[row]
        self._fill_list()
        self.edited.emit()

    def _move(self, offset: int) -> None:
        row = self.list.currentRow()
        target = row + offset
        if row < 0 or not 0 <= target < len(self.rules):
            return
        self.rules[row], self.rules[target] = self.rules[target], self.rules[row]
        self._fill_list()
        self.list.setCurrentRow(target)
        self.edited.emit()

    # -- panel ------------------------------------------------------------
    def _select(self, row: int) -> None:
        while self.panel_box.count():
            item = self.panel_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.rows = []
        rule = self._current()
        if rule is None:
            return

        heading = QLabel("Condition")
        heading.setObjectName("sectionTitle")
        self.panel_box.addWidget(heading)
        self.editor = ConditionEditor()
        try:
            self.editor.set_node(conditions.parse(rule.get("match") or "") if rule.get("match") else None)
        except conditions.ConditionError:
            self.editor.set_node(conditions.Match("name", "=", rule.get("match") or ""))
        self.editor.changed.connect(self._store)
        self._loaded = dict(rule.get("actions") or {})
        self.panel_box.addWidget(self.editor)

        heading = QLabel("What this rule sets")
        heading.setObjectName("sectionTitle")
        self.panel_box.addWidget(heading)
        for setting in schema.RULE_ACTIONS:
            row_widget = SettingRow(setting, (rule.get("actions") or {}).get(setting.name))
            row_widget.edited.connect(lambda *_a: self._store())
            self.rows.append(row_widget)
            self.panel_box.addWidget(row_widget)
        self.panel_box.addStretch(1)

    def _store(self) -> None:
        rule = self._current()
        if rule is None:
            return
        rule["match"] = self.editor.text() if hasattr(self, "editor") else rule.get("match", "")
        actions: dict[str, str] = {}
        for row in self.rows:
            name = row.setting.name
            # A spin box shows a number even when the rule never set it, so a
            # row only counts if it was already in the rule or was touched.
            if name not in getattr(self, "_loaded", {}) and not row.is_staged():
                continue
            value = row.value()
            if value in (None, ""):
                continue
            actions[name] = value
        rule["actions"] = actions
        row = self.list.currentRow()
        if row >= 0:
            self.list.blockSignals(True)
            self.list.item(row).setText(self._label(rule))
            self.list.blockSignals(False)
        self.edited.emit()

    # -- staging ----------------------------------------------------------
    def changes(self) -> list[dict]:
        return [self._copy(rule) for rule in self.rules]

    def summary(self) -> str:
        return f"{len(self.rules)} window rule{'s' if len(self.rules) != 1 else ''}"

    def is_staged(self) -> bool:
        return self.rules != self._initial

    def mark_clean(self) -> None:
        self._initial = [self._copy(rule) for rule in self.rules]
