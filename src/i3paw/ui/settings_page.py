"""One page per schema group: a list of typed rows, nothing else."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..schema.model import Group
from .editors import SettingRow


class GroupPage(QWidget):
    """Every setting in one schema group, read from the session on build."""

    edited = Signal()

    def __init__(self, session, group: Group, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.group = group
        self.rows: list[SettingRow] = []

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

        title = QLabel(group.name)
        title.setObjectName("pageTitle")
        box.addWidget(title)
        if group.blurb:
            blurb = QLabel(group.blurb)
            blurb.setObjectName("pageBlurb")
            blurb.setWordWrap(True)
            box.addWidget(blurb)
            box.addSpacing(8)

        for setting in group.settings:
            row = SettingRow(setting, session.value(setting) if setting.editable else None)
            row.edited.connect(lambda *_a: self.edited.emit())
            self.rows.append(row)
            box.addWidget(row)

        box.addStretch(1)
        scroll.setWidget(inner)

    def changes(self) -> dict[str, str]:
        """Only the rows that differ from what the file says."""
        out: dict[str, str] = {}
        for row in self.rows:
            if not row.setting.editable:
                continue
            value = row.value()
            if value is None or not row.is_staged():
                continue
            out[row.key()] = value
        return out

    def mark_clean(self) -> None:
        for row in self.rows:
            row.mark_clean()
