"""The condition builder: picom's match strings as clauses, not as text.

A condition is a join (``&&`` or ``||``) of clauses. A clause is either a test
against one of picom's targets or another join in brackets, so the widget nests
the same way the grammar does. The text under the clauses is what will be
written to the file, and it is built from the widgets rather than typed.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..schema import conditions

NO_OPERATOR = "(just the target)"


class MatchRow(QFrame):
    """One clause: a target, an operator, a value, and whether it is negated."""

    changed = Signal()
    removed = Signal()

    def __init__(self, match: conditions.Match | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("clauseRow")
        match = match or conditions.Match("name", "=", "")
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 4, 8, 4)
        row.setSpacing(8)

        self.negate = QCheckBox("not")
        self.negate.setChecked(match.negate)
        self.negate.setToolTip("Put a ! in front of this clause.")
        row.addWidget(self.negate)

        self.target = QComboBox()
        self.target.setEditable(True)
        self.target.addItems(list(conditions.TARGETS))
        self.target.setCurrentText(match.target)
        self.target.setMinimumWidth(130)
        self.target.setToolTip(
            "One of picom's targets, or any window property name such as _NET_WM_STATE."
        )
        row.addWidget(self.target)

        self.client = QCheckBox("client")
        self.client.setChecked(match.client)
        self.client.setToolTip("Look the property up on the client window instead of the frame.")
        row.addWidget(self.client)

        self.index = QLineEdit(match.index or "")
        self.index.setPlaceholderText("idx")
        self.index.setFixedWidth(48)
        self.index.setToolTip("Which value of a multi-value property, or * for any.")
        row.addWidget(self.index)

        self.operator = QComboBox()
        self.operator.setMinimumWidth(88)
        row.addWidget(self.operator)

        self.value = QLineEdit(match.pattern)
        self.value.setPlaceholderText("value")
        self.value.setMinimumWidth(90)
        row.addWidget(self.value, 1)

        remove = QPushButton("Remove")
        remove.setObjectName("smallButton")
        remove.setMaximumWidth(76)
        remove.clicked.connect(self.removed.emit)
        row.addWidget(remove)

        self._fill_operators(match.op)
        self.target.currentTextChanged.connect(self._target_changed)
        for widget in (self.value, self.index):
            widget.textChanged.connect(lambda *_a: self.changed.emit())
        for widget in (self.negate, self.client):
            widget.toggled.connect(lambda *_a: self.changed.emit())
        self.operator.currentTextChanged.connect(lambda *_a: self.changed.emit())

    def _target_changed(self, name: str) -> None:
        self._fill_operators(self.operator.currentText())
        self.changed.emit()

    def _fill_operators(self, keep: str) -> None:
        wanted = conditions.operators_for(self.target.currentText())
        self.operator.blockSignals(True)
        self.operator.clear()
        self.operator.addItem(NO_OPERATOR)
        for op in wanted:
            self.operator.addItem(op)
        for op in wanted:
            self.operator.addItem("!" + op)
        index = self.operator.findText(keep)
        self.operator.setCurrentIndex(index if index >= 0 else 1)
        self.operator.blockSignals(False)

    def match(self) -> conditions.Match:
        op = self.operator.currentText()
        op = "" if op == NO_OPERATOR else op
        return conditions.Match(
            self.target.currentText().strip(),
            op,
            self.value.text(),
            self.negate.isChecked(),
            self.index.text().strip() or None,
            self.client.isChecked(),
        )


class ConditionEditor(QWidget):
    """A join of clauses, and of bracketed joins."""

    changed = Signal()

    def __init__(self, node: object | None = None, depth: int = 0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.depth = depth
        self.children: list[QWidget] = []
        self.setObjectName("clauseGroup" if depth else "clauseRoot")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0 if depth == 0 else 10, 0, 0, 0)
        outer.setSpacing(4)

        head = QHBoxLayout()
        head.setSpacing(8)
        label = QLabel("Match all of" if depth == 0 else "bracketed group: match all of")
        head.addWidget(label)
        self.joiner = QComboBox()
        self.joiner.addItems(["&&", "||"])
        self.joiner.setToolTip("&& means and, || means or. && binds tighter.")
        head.addWidget(self.joiner)
        head.addStretch(1)
        outer.addLayout(head)

        self.rows = QVBoxLayout()
        self.rows.setSpacing(3)
        outer.addLayout(self.rows)

        buttons = QHBoxLayout()
        add_clause = QPushButton("Add a clause")
        add_clause.clicked.connect(lambda: self.add(conditions.Match("name", "=", "")))
        buttons.addWidget(add_clause)
        add_group = QPushButton("Add a bracketed group")
        add_group.clicked.connect(lambda: self.add_group())
        buttons.addWidget(add_group)
        buttons.addStretch(1)
        outer.addLayout(buttons)

        self.preview = QLabel("")
        self.preview.setObjectName("conditionPreview")
        self.preview.setWordWrap(True)
        outer.addWidget(self.preview)

        self.joiner.currentTextChanged.connect(lambda *_a: self._refresh())
        self.set_node(node)

    # -- structure --------------------------------------------------------
    def set_node(self, node: object | None) -> None:
        for widget in list(self.children):
            self._drop(widget)
        if node is None:
            self.add(conditions.Match("name", "=", ""))
            return
        if isinstance(node, conditions.Match):
            self.joiner.setCurrentText("&&")
            self.add(node)
            return
        self.joiner.setCurrentText(node.op)
        for item in node.items:
            if isinstance(item, conditions.Match):
                self.add(item)
            else:
                self.add_group(item)

    def add(self, match: conditions.Match) -> MatchRow:
        row = MatchRow(match)
        row.changed.connect(self._refresh)
        row.removed.connect(lambda r=row: self._drop(r))
        self.rows.addWidget(row)
        self.children.append(row)
        self._refresh()
        return row

    def add_group(self, node: object | None = None) -> ConditionEditor:
        group = ConditionEditor(node, depth=self.depth + 1)
        group.changed.connect(self._refresh)
        holder = QFrame()
        holder.setObjectName("clauseGroupFrame")
        box = QHBoxLayout(holder)
        box.setContentsMargins(4, 2, 4, 2)
        box.addWidget(group, 1)
        remove = QPushButton("Remove group")
        remove.setObjectName("smallButton")
        remove.clicked.connect(lambda: self._drop(holder))
        box.addWidget(remove, 0, Qt.AlignTop)
        self.rows.addWidget(holder)
        holder.editor = group  # type: ignore[attr-defined]
        self.children.append(holder)
        self._refresh()
        return group

    def _drop(self, widget: QWidget) -> None:
        if widget not in self.children:
            return
        self.children.remove(widget)
        self.rows.removeWidget(widget)
        widget.setParent(None)
        widget.deleteLater()
        self._refresh()

    # -- reading ----------------------------------------------------------
    def node(self) -> conditions.Node:
        items: list[object] = []
        for widget in self.children:
            if isinstance(widget, MatchRow):
                items.append(widget.match())
            else:
                items.append(widget.editor.node())  # type: ignore[attr-defined]
        if not items:
            return conditions.Match("name", "=", "")
        if len(items) == 1:
            return items[0]  # type: ignore[return-value]
        return conditions.Junction(self.joiner.currentText(), tuple(items))

    def text(self) -> str:
        return conditions.render(self.node())

    def problems(self) -> list[str]:
        return conditions.check(self.node())

    def _refresh(self) -> None:
        text = self.text()
        problems = self.problems()
        if problems:
            self.preview.setText("picom would refuse this: " + "; ".join(problems))
            self.preview.setProperty("bad", True)
        else:
            self.preview.setText(text)
            self.preview.setProperty("bad", False)
        self.preview.style().unpolish(self.preview)
        self.preview.style().polish(self.preview)
        self.changed.emit()
