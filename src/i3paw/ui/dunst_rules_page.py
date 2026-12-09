"""The notification rules page: the sections dunst applies in order.

A rule is a section with a name of its own, a set of filters that decide whether
it applies, and the settings it changes when it does. dunst applies rules in the
order they appear in the file, and a rule with no filter matches every
notification, so the page keeps the filters and the changes apart and says when a
rule has no filter at all.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..schema import dunst as schema
from ..tools.dunst import unquote
from .editors import SettingRow


class DunstRulesPage(QWidget):
    """The rule sections: which ones exist, and what each one matches and changes."""

    edited = Signal()

    def __init__(self, session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.rule: str | None = None
        self.rows: dict[tuple[str, str], SettingRow] = {}
        self.pending: tuple | None = None
        self.pending_edit = None
        self._loading = True

        outer = QHBoxLayout(self)
        outer.setContentsMargins(18, 12, 18, 12)
        outer.setSpacing(14)

        left = QVBoxLayout()
        left.setSpacing(8)
        heading = QLabel("Rules")
        heading.setObjectName("sectionTitle")
        left.addWidget(heading)
        note = QLabel("dunst applies these in the order they appear in the file.")
        note.setObjectName("pageBlurb")
        note.setWordWrap(True)
        left.addWidget(note)
        self.list = QListWidget()
        self.list.setMinimumWidth(230)
        self.list.setMaximumWidth(300)
        left.addWidget(self.list, 1)

        new_frame = QFrame()
        new_frame.setObjectName("settingRow")
        new_box = QVBoxLayout(new_frame)
        new_box.setContentsMargins(10, 8, 10, 8)
        new_box.setSpacing(6)
        new_box.addWidget(QLabel("New rule"))
        self.new_name = QLineEdit()
        self.new_name.setPlaceholderText("name, e.g. spotify")
        new_box.addWidget(self.new_name)
        self.create_button = QPushButton("Create")
        self.create_button.clicked.connect(self.create)
        new_box.addWidget(self.create_button)
        left.addWidget(new_frame)

        self.remove_button = QPushButton("Remove this rule")
        self.remove_button.clicked.connect(self.remove)
        left.addWidget(self.remove_button)

        # dunst applies rules in file order and a later rule overrides an earlier
        # one that set the same key, so the order is part of what a rule means.
        moves = QWidget()
        move_row = QHBoxLayout(moves)
        move_row.setContentsMargins(0, 0, 0, 0)
        self.up_button = QPushButton("Move up")
        self.up_button.clicked.connect(lambda: self.move(-1))
        self.down_button = QPushButton("Move down")
        self.down_button.clicked.connect(lambda: self.move(1))
        move_row.addWidget(self.up_button)
        move_row.addWidget(self.down_button)
        left.addWidget(moves)
        outer.addLayout(left)

        right = QVBoxLayout()
        right.setSpacing(8)
        self.title = QLabel("")
        self.title.setObjectName("sectionTitle")
        right.addWidget(self.title)
        self.blurb = QLabel("")
        self.blurb.setObjectName("pageBlurb")
        self.blurb.setWordWrap(True)
        right.addWidget(self.blurb)

        self.matches = QLabel("")
        self.matches.setObjectName("pageBlurb")
        self.matches.setWordWrap(True)
        right.addWidget(self.matches)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.body = QWidget()
        self.column = QVBoxLayout(self.body)
        self.column.setContentsMargins(0, 0, 8, 0)
        self.column.setSpacing(0)
        self.scroll.setWidget(self.body)
        right.addWidget(self.scroll, 1)

        self.status = QLabel("")
        self.status.setObjectName("pageBlurb")
        self.status.setWordWrap(True)
        right.addWidget(self.status)
        outer.addLayout(right, 1)

        self.list.currentRowChanged.connect(self._select)
        self._loading = False
        self.reload()

    # -- loading ----------------------------------------------------------
    def reload(self) -> None:
        self._loading = True
        names = self.session.rules()
        self.list.clear()
        for name in names:
            keys = self.keys_of(name)
            filters = [key for key in keys if schema.is_match(key)]
            if not keys:
                note = "no settings yet"
            elif not filters:
                # worth saying in the list: dunst applies this one to everything
                note = "matches everything"
            else:
                note = f"{len(filters)} filter" + ("" if len(filters) == 1 else "s")
            item = QListWidgetItem(f"{name}  ({note})")
            item.setData(Qt.UserRole, name)
            self.list.addItem(item)
        if self.rule not in names:
            self.rule = names[0] if names else None
        if self.rule:
            self.list.setCurrentRow(names.index(self.rule))
        self.pending = None
        self.pending_edit = None
        self._load_fields()
        self._loading = False

    def keys_of(self, name: str) -> list[str]:
        return [
            entry.key
            for path in self.session.files()
            for entry in self.session.docs[path].entries()
            if entry.section == name
        ]

    def _load_fields(self) -> None:
        while self.column.count():
            item = self.column.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.rows = {}
        if self.rule is None:
            self.title.setText("No rules")
            self.matches.setText("")
            self.up_button.setEnabled(False)
            self.down_button.setEnabled(False)
            self.blurb.setText(
                "This config has no rule section. A rule is a section with a name of its own: "
                "its filters decide which notifications it applies to, and the rest of its "
                "keys say what to change."
            )
            self.status.setText("")
            return
        keys = self.keys_of(self.rule)
        self.title.setText(f"[{self.rule}]")
        self.matches.setText(self.session.describe_rule(self.rule).capitalize() + ".")
        names = self.session.rules()
        position = names.index(self.rule) if self.rule in names else 0
        self.up_button.setEnabled(position > 0)
        self.down_button.setEnabled(position < len(names) - 1)
        self.blurb.setText(
            "Filters all have to match for the rule to apply. A rule with no filter matches "
            "every notification."
        )
        for title, fields in (
            ("Filters", schema.MATCH_FIELDS),
            ("What it changes", schema.SET_FIELDS),
        ):
            heading = QLabel(title)
            heading.setObjectName("sectionTitle")
            self.column.addWidget(heading)
            for name in fields:
                setting = schema.rule_field(name)
                if setting is None:
                    continue
                raw = self.session.raw(self.rule, name)
                row = SettingRow(setting, None if raw is None else unquote(raw))
                row.edited.connect(self._staged)
                self.rows[(self.rule, name)] = row
                self.column.addWidget(row)
        self.column.addStretch(1)
        warnings = self.session.rule_warnings(self.rule)
        self.status.setText(" ".join(warnings))

    # -- staging ----------------------------------------------------------
    def _staged(self, *_args) -> None:
        self.pending = ("options", self.rule)
        self.pending_edit = None
        self.edited.emit()

    def changes(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for (section, key), row in self.rows.items():
            if row.is_staged():
                value = row.value()
                out[f"{section} {key}"] = "" if value is None else value
        return out

    def staged_count(self) -> int:
        return len(self.changes())

    def is_staged(self) -> bool:
        return self.pending is not None or self.staged_count() > 0

    def summary(self) -> str:
        if self.pending and self.pending[0] in ("create", "remove"):
            verb, name = self.pending
            return f"{verb} rule [{name}]"
        count = self.staged_count()
        return f"{count} rule setting{'s' if count != 1 else ''}"

    def plan(self) -> list:
        if self.pending_edit is not None:
            return [self.pending_edit]
        triples = []
        for name, value in self.changes().items():
            section, key = name.split(" ", 1)
            triples.append((section, key, value))
        return self.session.plan_changes(triples)

    # -- operations -------------------------------------------------------
    def create(self) -> None:
        name = self.new_name.text().strip()
        try:
            edit = self.session.plan_add_rule(name)
        except (KeyError, ValueError) as error:
            self.status.setText(str(error))
            return
        self.pending = ("create", name)
        self.pending_edit = edit
        self.status.setText(f"Staged: a new rule [{name}] in {edit.path.name}.")
        self.edited.emit()

    def remove_message(self) -> str:
        name = self.rule or ""
        keys = self.keys_of(name)
        count = len(keys)
        filters = [key for key in keys if schema.is_match(key)]
        return (
            f"Remove the rule [{name}] and its {count} setting"
            f"{'' if count == 1 else 's'} from "
            f"{self.session.owner_section(name).name if self.session.owner_section(name) else 'the file'}?"
            f"\n\nIt currently matches on {len(filters)} filter"
            f"{'' if len(filters) == 1 else 's'}. Everything else in the file is left as it is, "
            "and the previous file is kept as a .bak."
        )

    def remove(self) -> None:
        if self.rule is None:
            return
        answer = QMessageBox.question(
            self,
            "Remove a rule",
            self.remove_message(),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            edit = self.session.plan_remove_rule(self.rule)
        except (KeyError, ValueError) as error:
            self.status.setText(str(error))
            return
        self.pending = ("remove", self.rule)
        self.pending_edit = edit
        self.status.setText(f"Staged: no rule [{self.rule}].")
        self.edited.emit()

    def move(self, delta: int) -> None:
        """Stage a move of this rule one place earlier or later in its file."""
        if self.rule is None:
            return
        try:
            edit = self.session.plan_move_rule(self.rule, delta)
        except (KeyError, ValueError) as error:
            self.status.setText(str(error))
            return
        self.pending = ("move", self.rule)
        self.pending_edit = edit
        self.status.setText(f"Staged: {edit.summary} in {edit.path.name}.")
        self.edited.emit()

    def _select(self, row: int) -> None:
        if self._loading or row < 0:
            return
        name = self.list.item(row).data(Qt.UserRole)
        if name == self.rule:
            return
        if self.is_staged():
            self._loading = True
            names = self.session.rules()
            self.list.setCurrentRow(names.index(self.rule) if self.rule in names else 0)
            self._loading = False
            self.status.setText(
                f"Staged changes belong to [{self.rule}]. Apply or discard them before "
                "switching rules, so they cannot land in the wrong section."
            )
            return
        self.rule = name
        self._load_fields()
