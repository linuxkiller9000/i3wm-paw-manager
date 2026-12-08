"""The wallpaper page: which setter, which image, and what is really on the root.

Three things this page is careful about, because they are the three ways a
wallpaper change goes wrong:

* the setter has to be installed, and the modes offered are the ones that build
  of that setter can actually do (hsetroot without a cover flag cannot fill);
* the image has to be a file on this machine, checked by the same asset gate the
  fonts and themes go through, so a path that does not exist is a sentence here
  and not a setter that fails after a backup was taken;
* something else may already be setting the wallpaper. The i3 config's ``exec``
  lines and a running manager are shown as they are, and not touched, because
  ``exec`` lines are on the list this app does not edit and a rotating manager
  will undo the change on its own timer.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..schema import appearance as schema
from ..tools import wallpaper as wallpaper_tools


class _Row(QFrame):
    """A label and a control, in the same shape as the settings rows."""

    def __init__(self, label: str, control: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("settingRow")
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 6, 12, 6)
        row.setSpacing(12)
        text = QLabel(label)
        text.setMinimumWidth(200)
        row.addWidget(text)
        row.addWidget(control, 1)
        self.control = control


class WallpaperPage(QWidget):
    """The wallpaper, as a choice and as a check."""

    edited = Signal()

    def __init__(
        self,
        session,
        discovery=None,
        parent: QWidget | None = None,
        *,
        pixmap=None,
        manager_probe=None,
    ) -> None:
        super().__init__(parent)
        self.session = session
        self.discovery = discovery
        self.pixmap = pixmap or wallpaper_tools.root_pixmap
        self.manager_probe = manager_probe or wallpaper_tools.managers_running
        self._loading = True
        self._staged: dict[tuple[str, str], str] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 12, 18, 12)
        outer.setSpacing(10)

        title = QLabel("Wallpaper")
        title.setObjectName("sectionTitle")
        outer.addWidget(title)

        self.blurb = QLabel("")
        self.blurb.setObjectName("pageBlurb")
        self.blurb.setWordWrap(True)
        outer.addWidget(self.blurb)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.body = QWidget()
        self.column = QVBoxLayout(self.body)
        self.column.setContentsMargins(0, 0, 8, 0)
        self.column.setSpacing(0)
        self.scroll.setWidget(self.body)
        outer.addWidget(self.scroll, 1)

        self.status = QLabel("")
        self.status.setObjectName("pageBlurb")
        self.status.setWordWrap(True)
        outer.addWidget(self.status)

        self.reload()
        self._loading = False

    # -- loading ----------------------------------------------------------
    def reload(self) -> None:
        while self.column.count():
            item = self.column.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._staged = {}
        current = self.session.current()
        self.blurb.setText(
            f"The wallpaper is not a config file: it is an X property set by a program. "
            f"This app records the choice in {self.session.path} and runs the setter, so the "
            "previous file is kept and the whole change can be put back."
        )

        self.setter_box = QComboBox()
        for name in schema.SETTERS:
            setter = self.session.setters.get(name)
            if setter is not None and setter.installed:
                self.setter_box.addItem(name)
            elif name == current.setter:
                self.setter_box.addItem(f"{name} (not installed)")
        if current.setter and current.setter in [
            self.setter_box.itemText(i) for i in range(self.setter_box.count())
        ]:
            self.setter_box.setCurrentText(current.setter)
        self.setter_box.currentTextChanged.connect(self._setter_changed)
        self.column.addWidget(_Row("Setter", self.setter_box))

        self.mode_box = QComboBox()
        self.mode_box.currentIndexChanged.connect(self._mode_changed)
        self.column.addWidget(_Row("Mode", self.mode_box))

        self.image_edit = QLineEdit(current.image)
        self.image_edit.setPlaceholderText("/home/you/Pictures/wall.png")
        self.image_edit.textChanged.connect(self._image_changed)
        browse = QPushButton("Browse")
        browse.clicked.connect(self._browse)
        holder = QWidget()
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(self.image_edit, 1)
        line.addWidget(browse)
        self.column.addWidget(_Row("Image", holder))

        self.colour_edit = QLineEdit(current.colour)
        self.colour_edit.setPlaceholderText("#1e1e2e, and only with hsetroot")
        self.colour_edit.textChanged.connect(self._colour_changed)
        self.column.addWidget(_Row("Flat colour", self.colour_edit))

        self._fill_modes(current.mode)
        self._outputs(current)

        self._note_setters()
        self._note_state()
        self._note_gaps()
        self.column.addStretch(1)
        self._note_staged()

    def _fill_modes(self, chosen: str) -> None:
        setter = self._setter()
        modes = setter.modes if setter is not None else schema.MODES
        self.mode_box.blockSignals(True)
        self.mode_box.clear()
        for mode in schema.MODES:
            if mode not in modes:
                continue
            self.mode_box.addItem(schema.MODE_LABELS[mode], mode)
        index = self.mode_box.findData(chosen)
        self.mode_box.setCurrentIndex(index if index >= 0 else 0)
        self.mode_box.blockSignals(False)
        self.mode_box.setEnabled(bool(modes))

    def _outputs(self, current) -> None:
        """Per-output rows, only for a setter that takes an output by name."""
        setter = self._setter()
        if setter is None or setter.per_output != "name":
            return
        monitors = wallpaper_tools.outputs()
        if not monitors:
            return
        heading = QLabel("Per output")
        heading.setObjectName("sectionTitle")
        self.column.addWidget(heading)
        note = QLabel(
            f"{setter.name} addresses a monitor by name. Leave a row empty to use the image above."
        )
        note.setObjectName("pageBlurb")
        note.setWordWrap(True)
        self.column.addWidget(note)
        self.output_edits: dict[str, QLineEdit] = {}
        for monitor in monitors:
            image, _mode = current.outputs.get(monitor, ("", ""))
            edit = QLineEdit(image)
            edit.setPlaceholderText("same as the image above")
            edit.textChanged.connect(
                lambda text, name=monitor: self._output_changed(name, text)
            )
            self.output_edits[monitor] = edit
            self.column.addWidget(_Row(monitor, edit))

    # -- notes ------------------------------------------------------------
    def _note_setters(self) -> None:
        lines: list[str] = []
        missing = [
            name
            for name in schema.SETTERS
            if name not in self.session.setters
        ]
        if missing:
            lines.append("Not installed: " + ", ".join(missing) + ".")
        for name, reason in wallpaper_tools.DEAD_SETTERS.items():
            lines.append(reason[0].upper() + reason[1:] + ".")
        if not self.session.setters:
            lines.append(
                "No wallpaper setter is installed, so nothing can put an image on the screen. "
                "This app never installs one."
            )
        if not lines:
            return
        note = QLabel("\n".join(lines))
        note.setObjectName("pageBlurb")
        note.setWordWrap(True)
        self.column.addWidget(note)

    def _note_state(self) -> None:
        lines: list[str] = []
        pixmap = self.pixmap()
        if pixmap:
            lines.append(f"The root window holds the pixmap {pixmap}.")
        elif self.session.env.get("DISPLAY"):
            lines.append(
                "_XROOTPMAP_ID is not set, so a transparent terminal shows black whatever "
                "the image is."
            )
        else:
            lines.append("There is no DISPLAY, so nothing can be applied to a screen here.")
        for launch in wallpaper_tools.launch_in_i3(self.discovery):
            lines.append(
                f"{launch.path.name} line {launch.line} already runs {launch.setter} at login: "
                f"{launch.text}. An exec line is not this app's to edit, so the last one to run "
                "wins."
            )
        running = self.manager_probe()
        if running:
            lines.append(
                f"{', '.join(running)} is running and re-sets the wallpaper on its own timer."
            )
        if not lines:
            return
        note = QLabel("\n".join(lines))
        note.setObjectName("pageBlurb")
        note.setWordWrap(True)
        self.column.addWidget(note)

    def _note_gaps(self) -> None:
        if not self.session.gaps:
            return
        note = QLabel(
            "Left alone, because this machine does not have it:\n"
            + "\n".join(gap.line() for gap in self.session.gaps)
        )
        note.setObjectName("pageBlurb")
        note.setWordWrap(True)
        self.column.addWidget(note)

    def _note_staged(self) -> None:
        if not self._staged:
            self.status.setText("")
            return
        parts = [f"{section} {key} = {value or '(empty)'}" for (section, key), value in self._staged.items()]
        self.status.setText("Staged: " + "; ".join(parts) + ".")

    # -- staging ----------------------------------------------------------
    def _setter(self):
        text = self.setter_box.currentText().replace(" (not installed)", "")
        return self.session.setters.get(text)

    def _setter_changed(self, _text: str) -> None:
        if self._loading:
            return
        current = self.session.current()
        name = self.setter_box.currentText().replace(" (not installed)", "")
        self._stage(wallpaper_tools.SECTION, "setter", name)
        self._fill_modes(self.mode_box.currentData() or current.mode)
        self.edited.emit()

    def _mode_changed(self, _index: int) -> None:
        if self._loading:
            return
        mode = self.mode_box.currentData()
        if mode:
            self._stage(wallpaper_tools.SECTION, "mode", mode)
        self.edited.emit()

    def _image_changed(self, text: str) -> None:
        if self._loading:
            return
        self._stage(wallpaper_tools.SECTION, "image", text.strip())
        self.edited.emit()

    def _colour_changed(self, text: str) -> None:
        if self._loading:
            return
        self._stage(wallpaper_tools.SECTION, "colour", text.strip())
        self.edited.emit()

    def _output_changed(self, monitor: str, text: str) -> None:
        if self._loading:
            return
        self._stage(f"{wallpaper_tools.OUTPUT_PREFIX}{monitor}", "image", text.strip())
        self.edited.emit()

    def _stage(self, section: str, key: str, value: str) -> None:
        current = self.session.raw(key, section) or ""
        if current == value:
            self._staged.pop((section, key), None)
        else:
            self._staged[(section, key)] = value
        self._note_staged()

    def _browse(self) -> None:
        chosen, _filter = QFileDialog.getOpenFileName(
            self, "Choose a wallpaper", str(Path.home()), "Images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)"
        )
        if chosen:
            self.image_edit.setText(chosen)

    # -- what the shell asks for -------------------------------------------
    def changes(self) -> dict[str, str]:
        return {f"{section} {key}": value for (section, key), value in self._staged.items()}

    def is_staged(self) -> bool:
        return bool(self._staged)

    def staged_count(self) -> int:
        return len(self._staged)

    def summary(self) -> str:
        return f"{self.staged_count()} wallpaper setting{'s' if self.staged_count() != 1 else ''}"

    def plan(self) -> list:
        if not self._staged:
            return []
        triples = [(section, key, value) for (section, key), value in self._staged.items()]
        edit = self.session.plan_changes(triples)
        return [edit] if edit is not None else []

    def paths(self) -> list:
        """The file this page edits, for the path in the header."""
        return [self.session.path]
