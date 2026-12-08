"""A format string editor: the text, and a palette that inserts into it.

Two rules, both from the brief:

* The string is edited as text, and the palette inserts at the cursor. Nothing
  here rebuilds the string from parts, so whatever was typed by hand survives a
  palette click.
* A tag the module documents gets a button. A tag it does not document is marked
  inside the text and left in the string, because polybar accepts it and prints
  it literally; refusing it would be this app inventing a rule polybar does not
  have.
"""

from __future__ import annotations

import re

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..schema import modules as module_schema

TAG_RE = re.compile(r"<([a-z0-9-]+)>")


class FormatEditor(QFrame):
    """One format string: its text, its documented tags, and what it cannot read."""

    edited = Signal()

    def __init__(self, module, setting, value: str | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.module = module
        self.setting = setting
        self._initial = value
        self._touched = False
        self._loading = True
        self.setObjectName("settingRow")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 8)
        layout.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(10)
        label = QLabel(setting.label)
        label.setMinimumWidth(220)
        label.setToolTip(setting.note or setting.name)
        head.addWidget(label)
        self.state = QLabel("")
        self.state.setFixedWidth(14)
        self.state.setStyleSheet("color: #f9e2af;")
        head.addWidget(self.state)
        head.addStretch(1)
        layout.addLayout(head)

        self.edit = QPlainTextEdit()
        self.edit.setPlainText(value or "")
        self.edit.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.edit.setFixedHeight(52)
        self.edit.setTabChangesFocus(True)
        self.edit.textChanged.connect(self._changed)
        layout.addWidget(self.edit)

        palette = QHBoxLayout()
        palette.setSpacing(6)
        tags = module_schema.documented_tags(module)
        self.tag_buttons: dict[str, QPushButton] = {}
        caption = QLabel("Insert")
        caption.setObjectName("pageBlurb")
        palette.addWidget(caption)
        for tag in tags:
            button = QPushButton(f"<{tag}>")
            button.setObjectName("tagButton")
            button.clicked.connect(lambda _checked=False, name=tag: self.insert(name))
            self.tag_buttons[tag] = button
            palette.addWidget(button)
        palette.addStretch(1)
        layout.addLayout(palette)

        self.marked = QLabel("")
        self.marked.setObjectName("pageBlurb")
        self.marked.setWordWrap(True)
        layout.addWidget(self.marked)

        self._loading = False
        self._refresh_marks()

    # -- editing ----------------------------------------------------------
    def insert(self, tag: str) -> None:
        """Put <tag> where the cursor is, leaving the rest of the string alone."""
        cursor = self.edit.textCursor()
        cursor.insertText(f"<{tag}>")
        self.edit.setTextCursor(cursor)
        self.edit.setFocus()

    def text(self) -> str:
        return self.edit.toPlainText()

    def value(self) -> str:
        return self.text()

    def unknown(self) -> tuple[str, ...]:
        return module_schema.unknown_tags(
            self.module, self.text(), module_schema.documented_tags(self.module)
        )

    def is_staged(self) -> bool:
        return self._touched and self.text() != self._initial

    def mark_clean(self) -> None:
        self._initial = self.text()
        self._touched = False
        self.state.setText("")

    # -- feedback ---------------------------------------------------------
    def _changed(self) -> None:
        self._refresh_marks()
        if self._loading:
            return
        self._touched = True
        staged = self.is_staged()
        self.state.setText("●" if staged else "")
        self.setProperty("staged", staged)
        self.style().unpolish(self)
        self.style().polish(self)
        self.edited.emit()

    def _refresh_marks(self) -> None:
        """Mark tags the module does not document; never remove them."""
        known = set(module_schema.documented_tags(self.module))
        selections = []
        for match in TAG_RE.finditer(self.text()):
            if match.group(1) in known:
                continue
            cursor = QTextCursor(self.edit.document())
            cursor.setPosition(match.start())
            cursor.setPosition(match.end(), QTextCursor.KeepAnchor)
            selection = QTextEdit.ExtraSelection()
            selection.cursor = cursor
            fmt = QTextCharFormat()
            fmt.setBackground(QColor("#4a3a12"))
            fmt.setForeground(QColor("#f9e2af"))
            selection.format = fmt
            selections.append(selection)
        self.edit.setExtraSelections(selections)

        unknown = self.unknown()
        if unknown:
            self.marked.setText(
                "Not a tag this module documents: "
                + ", ".join(f"<{tag}>" for tag in unknown)
                + ". polybar prints it as it stands, so it stays in the string."
            )
        else:
            self.marked.setText("")
