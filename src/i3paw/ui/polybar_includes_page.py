"""The include directives: what this config is actually made of.

polybar reads include-file as if the directive had been replaced by the file's
contents, and an included file may include more, so the config polybar reads is
the primary file plus everything it pulls in. This page lists every directive
the app followed, what it resolved to, and what those files contain, so a module
that comes from modules.ini is not a mystery when it shows up in the list.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


class PolybarIncludesPage(QWidget):
    """Every include directive, and the two things you can do to one."""

    edited = Signal()

    def __init__(self, session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.pending: tuple | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 12, 18, 12)
        outer.setSpacing(10)

        title = QLabel("Includes")
        title.setObjectName("sectionTitle")
        outer.addWidget(title)

        blurb = QLabel(
            "polybar reads an include-file as if the directive had been replaced by that "
            "file's contents, and an included file may include more, so the config is every "
            "file below, not just the one polybar is started with. A relative path is "
            "resolved against the file that writes it."
        )
        blurb.setObjectName("pageBlurb")
        blurb.setWordWrap(True)
        outer.addWidget(blurb)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.body = QWidget()
        self.column = QVBoxLayout(self.body)
        self.column.setContentsMargins(0, 0, 8, 0)
        self.column.setSpacing(0)
        self.scroll.setWidget(self.body)
        outer.addWidget(self.scroll, 1)

        add_frame = QFrame()
        add_frame.setObjectName("settingRow")
        add_box = QHBoxLayout(add_frame)
        add_box.setContentsMargins(12, 8, 12, 8)
        add_box.setSpacing(8)
        add_box.addWidget(QLabel("Add an include"))
        self.kind = QComboBox()
        self.kind.addItem("include-file", "include-file")
        self.kind.addItem("include-directory", "include-directory")
        add_box.addWidget(self.kind)
        self.path = QLineEdit()
        self.path.setPlaceholderText("path, relative to this file or absolute")
        add_box.addWidget(self.path, 1)
        self.add_button = QPushButton("Add")
        self.add_button.clicked.connect(self.add)
        add_box.addWidget(self.add_button)
        outer.addWidget(add_frame)

        self.status = QLabel("")
        self.status.setObjectName("pageBlurb")
        self.status.setWordWrap(True)
        outer.addWidget(self.status)

        self.reload()

    # -- loading ----------------------------------------------------------
    def reload(self) -> None:
        while self.column.count():
            item = self.column.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        includes = self.session.includes()
        if not includes:
            note = QLabel("This config includes nothing: everything is in one file.")
            note.setObjectName("pageBlurb")
            self.column.addWidget(note)
        for include in includes:
            self.column.addWidget(self._row(include))
        unloaded = self.session.unloaded_includes()
        if unloaded:
            note = QLabel(
                "Not read by this app: "
                + ", ".join(path.name for path in unloaded)
                + ". polybar reads them, so the list of modules is missing whatever they define."
            )
            note.setObjectName("pageBlurb")
            note.setWordWrap(True)
            self.column.addWidget(note)
        self.column.addStretch(1)

    def _row(self, include) -> QWidget:
        frame = QFrame()
        frame.setObjectName("settingRow")
        box = QHBoxLayout(frame)
        box.setContentsMargins(12, 8, 12, 8)
        box.setSpacing(12)

        text = QVBoxLayout()
        text.setSpacing(2)
        line = QLabel(f"{include.key} = {include.written}")
        line.setObjectName("settingName")
        text.addWidget(line)
        text.addWidget(QLabel(self.describe(include)))
        box.addLayout(text, 1)

        if include.cycle:
            line.setEnabled(False)
        else:
            remove = QPushButton("Remove")
            remove.clicked.connect(lambda: self.remove(include))
            box.addWidget(remove)
        return frame

    @staticmethod
    def describe(include) -> str:
        """What a directive resolved to, in one line, without guessing."""
        if include.missing:
            return "not found: nothing is read from it"
        names = ", ".join(path.name for path in include.resolved)
        sections = f"{include.sections} section" + ("" if include.sections == 1 else "s")
        where = f"in {include.source.name}"
        if include.cycle:
            return f"{names} includes itself {where}; polybar will not load this"
        if not include.loaded:
            return f"{names}: {sections}, not read by this app"
        return f"{names}: {sections}"

    # -- operations -------------------------------------------------------
    def add(self) -> None:
        key = self.kind.currentData()
        written = self.path.text().strip()
        try:
            edit = self.session.plan_add_include(key, written)
        except (KeyError, ValueError) as error:
            self.status.setText(str(error))
            return
        self.pending = ("add", key, written)
        self.status.setText(f"Staged: {key} = {written} is added to {edit.path.name}.")
        self.edited.emit()

    def remove_message(self, include) -> str:
        return (
            f"Remove {include.key} = {include.written} from {include.source.name}?\n\n"
            f"The file {include.written} is left where it is. polybar will stop reading it, "
            "so anything it defines leaves the bar."
        )

    def remove(self, include) -> None:
        answer = QMessageBox.question(
            self,
            "Remove an include",
            self.remove_message(include),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.session.plan_remove_include(include)
        except (KeyError, ValueError) as error:
            self.status.setText(str(error))
            return
        self.pending = ("remove", include)
        self.status.setText(
            f"Staged: {include.key} = {include.written} is taken out of {include.source.name}."
        )
        self.edited.emit()

    # -- the page contract ------------------------------------------------
    def changes(self) -> dict[str, str]:
        if self.pending is None:
            return {}
        if self.pending[0] == "add":
            return {f"+ {self.pending[1]} = {self.pending[2]}": ""}
        include = self.pending[1]
        return {f"- {include.key} = {include.written}": ""}

    def staged_count(self) -> int:
        return len(self.changes())

    def is_staged(self) -> bool:
        return self.staged_count() > 0

    def summary(self) -> str:
        return next(iter(self.changes()), "")

    def plan(self) -> list:
        if self.pending is None:
            return []
        if self.pending[0] == "add":
            return [self.session.plan_add_include(self.pending[1], self.pending[2])]
        return [self.session.plan_remove_include(self.pending[1])]
