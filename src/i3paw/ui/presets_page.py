"""The Looks page: pick a look, read the diff, apply the whole thing.

The page is built around one rule and says it in the one place a person would
otherwise expect the opposite: a look is not an undo. It sets the keys it names
and leaves every other key exactly as it is, so applying one after another is
complete for the keys they share and additive for the rest.

What the page shows before anything is written is the review the transaction
would run again at the top of `apply()`: the same check, the same diffs, the same
coverage table. Nothing here writes on its own.
"""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..presets import store
from ..presets.adapter import PresetError
from ..presets.components import label as component_label
from ..presets.engine import Outcome, build
from ..presets.transaction import Review, apply, review
from ..render import previews_root

class PreviewLabel(QLabel):
    """The picture, which opens at full size when clicked.

    At the column's width the render's own annotation strip is unreadable, and
    the strip is the honest part of the picture, so the label says it can be
    opened and a click does that.
    """

    clicked = Signal()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt's name
        self.clicked.emit()
        super().mousePressEvent(event)


NOTE = (
    "A look is not an undo. It sets the keys it names and leaves every other key "
    "alone, so your own extras survive, and a key the look does not name keeps "
    "its value."
)


class LookDialog(QDialog):
    """The diff and the coverage table, for one look, before it is applied."""

    def __init__(self, preset_name: str, result: Review, parent=None) -> None:
        super().__init__(parent)
        self.result = result
        self.setWindowTitle(f"{preset_name}: what will change")
        self.resize(900, 640)

        outer = QVBoxLayout(self)
        title = QLabel(preset_name)
        title.setObjectName("pageTitle")
        outer.addWidget(title)

        verdict = QLabel(
            "Every file checked and every candidate validated. Nothing is written until Apply."
            if result.ok
            else f"This look cannot be applied: {result.reason}"
        )
        verdict.setObjectName("pageBlurb")
        verdict.setWordWrap(True)
        outer.addWidget(verdict)

        self.body = QTextEdit()
        self.body.setReadOnly(True)
        self.body.setObjectName("presetDiff")
        self.body.setPlainText(result.table() + "\n\n" + (result.diff or "no file changes"))
        outer.addWidget(self.body, 1)

        buttons = QDialogButtonBox()
        self.apply_button = buttons.addButton("Apply", QDialogButtonBox.AcceptRole)
        self.apply_button.setObjectName("primaryButton")
        self.apply_button.setEnabled(result.ok and result.changed)
        buttons.addButton("Cancel", QDialogButtonBox.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)


class PresetsPage(QWidget):
    """The seven shipped looks and the setups saved on this machine."""

    def __init__(self, adapters: dict, guard, parent: QWidget | None = None, *,
                 looks=None, font_reason=None, gate=None) -> None:
        super().__init__(parent)
        self.adapters = adapters
        self.guard = guard
        self.font_reason = font_reason
        self.gate = gate
        self.looks = list(looks if looks is not None else store.all_looks())
        self.outcome: Outcome | None = None
        self.excluded: set[str] = set()
        self.report_text = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 12, 18, 12)
        outer.setSpacing(10)

        title = QLabel("Looks")
        title.setObjectName("pageTitle")
        outer.addWidget(title)

        blurb = QLabel(NOTE)
        blurb.setObjectName("pageBlurb")
        blurb.setWordWrap(True)
        outer.addWidget(blurb)

        middle = QHBoxLayout()
        middle.setSpacing(14)

        self.list = QListWidget()
        self.list.setObjectName("looksList")
        self.list.setFixedWidth(260)
        for look in self.looks:
            item = QListWidgetItem(look.name)
            item.setData(Qt.UserRole, look.id)
            self.list.addItem(item)
        self.list.currentRowChanged.connect(self._selected)
        middle.addWidget(self.list)

        side = QVBoxLayout()
        side.setSpacing(8)
        self.heading = QLabel("")
        self.heading.setObjectName("sectionTitle")
        side.addWidget(self.heading)
        self.description = QLabel("")
        self.description.setObjectName("pageBlurb")
        self.description.setWordWrap(True)
        side.addWidget(self.description)
        self.summary = QLabel("")
        self.summary.setObjectName("pageBlurb")
        self.summary.setWordWrap(True)
        side.addWidget(self.summary)

        self.components_box = QWidget()
        self.components = QHBoxLayout(self.components_box)
        self.components.setContentsMargins(0, 0, 0, 0)
        self.components.setSpacing(12)
        side.addWidget(self.components_box)

        row = QHBoxLayout()
        self.review_button = QPushButton("Review the changes")
        self.review_button.setObjectName("primaryButton")
        self.review_button.clicked.connect(self.open_review)
        row.addWidget(self.review_button)
        self.apply_button = QPushButton("Apply")
        self.apply_button.clicked.connect(self.apply_look)
        row.addWidget(self.apply_button)
        row.addStretch(1)
        side.addLayout(row)

        self.status = QLabel("")
        self.status.setObjectName("pageBlurb")
        self.status.setWordWrap(True)
        side.addWidget(self.status)

        self.preview = PreviewLabel("")
        self.preview.setObjectName("lookPreview")
        self.preview.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.preview.setToolTip("Click for the picture at full size")
        self.preview.clicked.connect(self.open_preview)
        side.addWidget(self.preview)
        self.preview_note = QLabel("")
        self.preview_note.setObjectName("pageBlurb")
        self.preview_note.setWordWrap(True)
        side.addWidget(self.preview_note)
        # The strip's lines again, as text: the limits have to be readable
        # without opening anything, and selectable so they can be quoted.
        self.preview_limits = QLabel("")
        self.preview_limits.setObjectName("pageBlurb")
        self.preview_limits.setWordWrap(True)
        self.preview_limits.setTextInteractionFlags(Qt.TextSelectableByMouse)
        side.addWidget(self.preview_limits)
        # Without this the column spreads its widgets over the whole height and
        # the description, the summary and the buttons float apart.
        side.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        holder = QWidget()
        holder.setLayout(side)
        scroll.setWidget(holder)
        middle.addWidget(scroll, 1)
        outer.addLayout(middle, 1)

        if self.looks:
            self.list.setCurrentRow(0)

    # -- the look on show -------------------------------------------------
    @property
    def look(self):
        row = self.list.currentRow()
        return self.looks[row] if 0 <= row < len(self.looks) else None

    def select_look(self, look_id: str) -> None:
        for index, look in enumerate(self.looks):
            if look.id == look_id:
                self.list.setCurrentRow(index)
                return
        raise KeyError(look_id)

    def _selected(self, *_args) -> None:
        look = self.look
        self._clear_components()
        if look is None:
            self.heading.setText("")
            self.description.setText("")
            self.summary.setText("")
            self.preview.setPixmap(QPixmap())
            self.preview_note.setText("")
            self.outcome = None
            return
        self.heading.setText(look.name)
        self.description.setText(look.preset.description or "")
        self.excluded = set()
        self._build()
        self._show_preview(look)
        self._add_components()
        self.status.setText("")

    def _build(self) -> None:
        look = self.look
        if look is None:
            self.outcome = None
            return
        kwargs = {"exclude": sorted(self.excluded)} if self.excluded else {}
        if self.font_reason is not None:
            kwargs["font_reason"] = self.font_reason
        if self.gate is not None:
            kwargs["gate"] = self.gate
        try:
            self.outcome = build(look.preset, self.adapters, **kwargs)
        except PresetError as error:
            self.outcome = None
            self.status.setText(str(error))
            self.summary.setText("")
            return
        counts = []
        for plan in self.outcome.plans:
            if plan.changed:
                counts.append(f"{len(plan.rows)} for {plan.adapter}")
        text = f"{look.preset.summary()}"
        if counts:
            # Rows, not keys: a font slot and an asset are entries too, so the
            # per-tool numbers do not add up to the key count above them.
            text += " - entries: " + ", ".join(counts)
        if self.outcome.skipped:
            text += f". {len(self.outcome.skipped)} entr" + (
                "y" if len(self.outcome.skipped) == 1 else "ies"
            ) + " will not land"
        self.summary.setText(text)

    def _show_preview(self, look) -> None:
        """The rendered picture, or the sentence that says there is none yet.

        The caption is part of the picture, not decoration: the render is a
        standard layout with the harness's own sample windows, and calling it
        his desktop would be a lie about what he is looking at.
        """
        picture = previews_root() / "renders" / f"{look.id}.png"
        if not picture.exists():
            self.preview.setPixmap(QPixmap())
            self.preview_note.setText("No preview has been rendered for this look yet.")
            self.preview_limits.setText("")
            self._preview_path = None
            return
        self._preview_path = picture
        pixmap = QPixmap(str(picture))
        width = max(360, min(560, self.width() - 380))
        self.preview.setPixmap(pixmap.scaledToWidth(width, Qt.SmoothTransformation))
        self.preview_note.setText(
            "This look on a standard layout, not your desktop: one screen, the renderer's "
            "own sample windows, and the bar and notifier only where this machine can run them. "
            "Click the picture for it at full size."
        )
        sidecar = previews_root() / "renders" / f"{look.id}.json"
        lines: list[str] = []
        if sidecar.exists():
            try:
                lines = list(json.loads(sidecar.read_text(encoding="utf-8")).get("annotations", ()))
            except (OSError, ValueError):
                lines = []
        self.preview_limits.setText("\n".join(lines))

    def open_preview(self) -> None:
        """The picture at its real size, in a window that scrolls."""
        path = getattr(self, "_preview_path", None)
        if path is None or not path.exists():
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Preview at full size")
        outer = QVBoxLayout(dialog)
        area = QScrollArea(dialog)
        area.setWidgetResizable(True)
        picture = QLabel()
        picture.setPixmap(QPixmap(str(path)))
        area.setWidget(picture)
        outer.addWidget(area)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        outer.addWidget(buttons)
        dialog.resize(1200, 800)
        dialog.exec()

    # -- leaving components out -------------------------------------------
    def _clear_components(self) -> None:
        while self.components.count():
            item = self.components.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _add_components(self) -> None:
        # every component the look touches, in the engine's own order, including
        # the ones this machine cannot take: a checkbox that disappears because
        # a tool is missing would hide a component the look does set
        found: list[str] = list(self.outcome.components) if self.outcome else []
        for component in found:
            box = QCheckBox(component_label(component))
            box.setChecked(component not in self.excluded)
            box.setProperty("component", component)
            box.toggled.connect(lambda checked, name=component: self.toggle_component(name, checked))
            self.components.addWidget(box)
        self.components.addStretch(1)

    def toggle_component(self, component: str, checked: bool) -> None:
        if checked:
            self.excluded.discard(component)
        else:
            self.excluded.add(component)
        self._build()
        self._clear_components()
        self._add_components()

    # -- the two buttons --------------------------------------------------
    def review(self) -> Review:
        assert self.outcome is not None, "no look is selected"
        return self.outcome.review(self.adapters)

    def open_review(self) -> LookDialog | None:
        if self.outcome is None or self.look is None:
            return None
        dialog = LookDialog(self.look.name, self.review(), self)
        self.last_dialog = dialog
        return dialog

    def apply_look(self) -> None:
        if self.outcome is None or self.look is None:
            return
        report = apply(self.outcome.plans, self.adapters, guard=self.guard)
        self.report_text = report.text()
        self.status.setText(self.report_text.splitlines()[0] if self.report_text else report.reason)


def add_page(window) -> None:
    """Put the Looks page in the window, built on the adapters this build has."""
    from ..presets import adapters as adapter_build

    page = PresetsPage(
        adapter_build.build(guard=window.guard),
        window.guard,
        # Without the gate every theme, icon and cursor name in a look is
        # skipped as "nothing checks what is installed", so a look would quietly
        # never set the three names it is there to set.
        gate=getattr(getattr(window, "gtk_session", None), "gate", None),
    )
    window.presets_page = page
    window._add_page("Looks", page)
