"""The terminal page: what he runs, what it looks like, and what will not land.

Three sections, in the order a person thinks about them.

* **Which terminal.** Detection is not a guess: the page shows the evidence it
  ranked (the i3 binding that launches it, an existing config file, a running
  process, an installed binary, ``$TERM``) and lets the choice be pinned when the
  evidence is a tie. A pinned choice is remembered in the app's own settings.
* **alacritty.** The palette, the window, the font slot and the cursor, one row
  per key alacritty documents, each showing the file it is written in when that
  is an imported theme rather than the main config.
* **X resources.** Font rendering and the pointer, plus xterm's and urxvt's
  colours when either of them is the terminal in use.

A font family whose font is not installed is shown as missing and is not staged:
that is the rule the whole app keeps, and it is visible here rather than only in
the diff.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..config import terminals as terminal_detection
from ..schema import alacritty as alacritty_schema
from ..schema import xresources as xresources_schema
from ..schema.model import FONT
from .editors import SettingRow

FALLBACK_BACKGROUND = "#181818"
FALLBACK_FOREGROUND = "#d8d8d8"


class Swatch(QFrame):
    """One colour, as a block with its hex under it."""

    def __init__(self, name: str, value: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("swatch")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        row = QVBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        block = QLabel("")
        block.setFixedHeight(30)
        block.setMinimumWidth(54)
        block.setStyleSheet(
            f"background: {value if value.startswith('#') else FALLBACK_BACKGROUND};"
            " border-radius: 3px; border: 1px solid #313244;"
        )
        row.addWidget(block)
        caption = QLabel(name)
        caption.setObjectName("swatchCaption")
        caption.setAlignment(Qt.AlignCenter)
        row.addWidget(caption)


class PalettePreview(QFrame):
    """The palette as a terminal window would show it, above the rows."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("palettePreview")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        self.screen = QLabel("")
        self.screen.setObjectName("paletteScreen")
        self.screen.setTextFormat(Qt.RichText)
        outer.addWidget(self.screen)
        self.normal_row = QHBoxLayout()
        self.normal_row.setSpacing(4)
        outer.addLayout(self.normal_row)
        self.bright_row = QHBoxLayout()
        self.bright_row.setSpacing(4)
        outer.addLayout(self.bright_row)

    def set_palette(
        self,
        normal: list[str],
        bright: list[str],
        background: str,
        foreground: str,
        family: str = "",
        size: str = "",
    ) -> None:
        background = background if background.startswith("#") else FALLBACK_BACKGROUND
        foreground = foreground if foreground.startswith("#") else FALLBACK_FOREGROUND
        font = f"{family} " if family else ""
        self.screen.setStyleSheet(
            f"background: {background}; color: {foreground}; border-radius: 4px;"
            f" padding: 10px; font-family: '{family or 'monospace'}';"
        )
        self.screen.setText(
            f"<span style='font-size:13px'>{font}$ i3paw doctor</span><br>"
            f"<span style='color:{normal[2] if len(normal) > 2 else foreground}'>ok</span>"
            f"  {len(normal) + len(bright)} colours, {size or '?'} pt"
        )
        for row, values in ((self.normal_row, normal), (self.bright_row, bright)):
            while row.count():
                item = row.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            for index, value in enumerate(values):
                row.addWidget(Swatch(str(index if values is normal else index + 8), value))
            row.addStretch(1)


class TerminalPage(QWidget):
    """The page itself."""

    edited = Signal()

    def __init__(self, adapter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.adapter = adapter
        self.rows: list[SettingRow] = []
        self._skipped: list[tuple[str, str]] = []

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

        title = QLabel("Terminal")
        title.setObjectName("pageTitle")
        box.addWidget(title)
        blurb = QLabel(
            "alacritty's colours, window and font, written as TOML; then the X resources "
            "that decide font rendering and the pointer for every Xft application. Nothing "
            "is written until Review and apply, and every file is checked with alacritty "
            "itself before it stays on disk."
        )
        blurb.setObjectName("pageBlurb")
        blurb.setWordWrap(True)
        box.addWidget(blurb)

        box.addWidget(self._detection_card())

        self.preview = PalettePreview()
        box.addWidget(self.preview)

        if self.adapter.alacritty is not None:
            self._add_groups(box, alacritty_schema.GROUPS, self.adapter.alacritty, alacritty=True)
        else:
            box.addWidget(
                self._note(
                    "No alacritty config was found. Nothing here can be written for it: "
                    "alacritty looks for $XDG_CONFIG_HOME/alacritty/alacritty.toml, "
                    "~/.config/alacritty/alacritty.toml, ~/.alacritty.toml and "
                    "/etc/alacritty/alacritty.toml."
                )
            )

        if self.adapter.xresources is not None:
            box.addSpacing(14)
            heading = QLabel("X resources")
            heading.setObjectName("sectionTitle")
            box.addWidget(heading)
            box.addWidget(
                self._note(
                    f"{self.adapter.xresources.primary} is merged into the X server with "
                    "xrdb -merge. A merge reaches windows opened afterwards, not the ones "
                    "already on screen."
                )
            )
            wanted = [xresources_schema.RENDERING_GROUP, xresources_schema.CURSOR_GROUP]
            if self._uses("xterm"):
                wanted.append(xresources_schema.XTERM_GROUP)
            if self._uses("urxvt"):
                wanted.append(xresources_schema.URXVT_GROUP)
            self._add_groups(box, tuple(wanted), self.adapter.xresources, alacritty=False)

        for note in list(self.adapter.alacritty.notes if self.adapter.alacritty else []):
            box.addWidget(self._note(note))

        box.addStretch(1)
        scroll.setWidget(inner)
        self._refresh_preview()

    # -- building ---------------------------------------------------------
    def _note(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("sectionBlurb")
        label.setWordWrap(True)
        return label

    def _uses(self, terminal_id: str) -> bool:
        """Is this terminal the one in use, or one that is really installed?

        A shared ``~/.Xresources`` counts as a config file for both xterm and
        urxvt, so the file alone is not evidence that either is on this machine.
        The rows appear when the terminal is chosen, installed or running.
        """
        detection = self.adapter.detection
        if detection.chosen is not None and detection.chosen.id == terminal_id:
            return True
        candidate = detection.candidate(terminal_id)
        if candidate is None:
            return False
        return bool({"installed", "running now"} & set(candidate.kinds))

    def _detection_card(self) -> QWidget:
        card = QFrame()
        card.setObjectName("detectionCard")
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 12, 14, 12)
        box.setSpacing(6)

        detection = self.adapter.detection
        line = QHBoxLayout()
        heading = QLabel("The terminal this machine runs")
        heading.setObjectName("sectionTitle")
        line.addWidget(heading)
        line.addStretch(1)
        self.choice = QComboBox()
        self.choice.addItem("(not chosen)", "")
        for terminal in terminal_detection.X11:
            self.choice.addItem(terminal.label, terminal.id)
        chosen = detection.chosen.id if detection.chosen is not None else ""
        index = self.choice.findData(chosen)
        self.choice.setCurrentIndex(index if index >= 0 else 0)
        self.choice.currentIndexChanged.connect(self._remember)
        line.addWidget(self.choice)
        box.addLayout(line)

        self.summary = QLabel("")
        self.summary.setObjectName("pageBlurb")
        self.summary.setWordWrap(True)
        box.addWidget(self.summary)

        self.evidence = QLabel("")
        self.evidence.setObjectName("sectionBlurb")
        self.evidence.setWordWrap(True)
        box.addWidget(self.evidence)
        self._refresh_detection()
        return card

    def _refresh_detection(self) -> None:
        detection = self.adapter.detection
        if detection.chosen is None:
            self.summary.setText("No terminal was found. Nothing will be written until one is chosen.")
        else:
            where = self.adapter.alacritty.primary if self.adapter.alacritty else None
            text = f"{detection.chosen.label}"
            if detection.ambiguous:
                text += ", which is the likeliest but not by much"
            if detection.chosen.writable and where is not None:
                text += f", configured in {where}"
            elif detection.chosen.note:
                text += f": {detection.chosen.note}"
            self.summary.setText(text)
        lines: list[str] = []
        if detection.chosen is not None:
            for item in detection.evidence_for(detection.chosen.id):
                lines.append(f"{item.kind}: {item.detail}")
        for note in detection.notes:
            lines.append(note)
        self.evidence.setText("\n".join(lines))

    def _remember(self, _index: int) -> None:
        chosen = self.choice.currentData() or None
        try:
            terminal_detection.remember(chosen)
        except (OSError, ValueError) as error:  # pragma: no cover - shown, not swallowed
            self.evidence.setText(f"the choice could not be remembered: {error}")
            return
        self.adapter.detection = terminal_detection.detect()
        self._refresh_detection()

    def _add_groups(self, box: QVBoxLayout, groups, session, *, alacritty: bool) -> None:
        for group in groups:
            box.addSpacing(12)
            heading = QLabel(group.name)
            heading.setObjectName("sectionTitle")
            box.addWidget(heading)
            if group.blurb:
                note = QLabel(group.blurb)
                note.setObjectName("sectionBlurb")
                note.setWordWrap(True)
                box.addWidget(note)
            for setting in group.settings:
                row = SettingRow(setting, session.value(setting))
                row.edited.connect(lambda *_args: self._on_edited())
                self.rows.append(row)
                box.addWidget(row)
                owner = session.source(setting) if not alacritty else session.source(setting)
                if owner is not None and session.primary is not None and owner != session.primary:
                    row.set_badge(f"in {owner.name}")
                if setting.kind == FONT:
                    current = session.value(setting)
                    if current:
                        status = self.adapter.fonts(current)
                        row.set_badge(
                            f"{current} is installed"
                            if status.installed
                            else f"{current} is not installed: {status.reason}"
                        )

    # -- staging ----------------------------------------------------------
    def _on_edited(self) -> None:
        self._refresh_preview()
        self.edited.emit()

    def _refresh_preview(self) -> None:
        def colour(key: str, fallback: str) -> str:
            for row in self.rows:
                if row.setting.name == key:
                    return row.value() or fallback
            return fallback

        normal = [
            colour(f"colors.normal.{name}", FALLBACK_FOREGROUND)
            for name in alacritty_schema.COLOUR_NAMES
        ]
        bright = [
            colour(f"colors.bright.{name}", FALLBACK_FOREGROUND)
            for name in alacritty_schema.COLOUR_NAMES
        ]
        self.preview.set_palette(
            normal,
            bright,
            colour("colors.primary.background", FALLBACK_BACKGROUND),
            colour("colors.primary.foreground", FALLBACK_FOREGROUND),
            family=colour("font.normal.family", ""),
            size=colour("font.size", ""),
        )

    def changes(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for row in self.rows:
            if not row.is_staged():
                continue
            value = row.value()
            if value is None:
                continue
            out[row.setting.name] = value
        return out

    def skipped(self) -> list[tuple[str, str]]:
        return list(self._skipped)

    def is_staged(self) -> bool:
        return bool(self.changes())

    def mark_clean(self) -> None:
        for row in self.rows:
            row.mark_clean()

    def plan(self) -> list:
        """One edit per file, built by the session that owns the key."""
        changes = self.changes()
        self._skipped = []
        alacritty_changes = {
            key: value for key, value in changes.items() if key in alacritty_schema.BY_KEY
        }
        resource_changes = {
            key: value for key, value in changes.items() if key in xresources_schema.BY_KEY
        }
        edits: list = []
        if alacritty_changes and self.adapter.alacritty is not None:
            result = self.adapter.alacritty.plan_changes(alacritty_changes)
            edits.extend(result.edits)
            self._skipped.extend(result.skipped)
        if resource_changes and self.adapter.xresources is not None:
            result = self.adapter.xresources.plan_changes(resource_changes)
            edits.extend(result.edits)
            self._skipped.extend(result.skipped)
        return edits


__all__ = ["PalettePreview", "Swatch", "TerminalPage"]
