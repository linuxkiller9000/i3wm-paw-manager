"""The page a tool gets when the app could not find its config.

A page that disappears because discovery found nothing looks, from the outside,
exactly like an app that does not do that thing at all. So every tool keeps its
sidebar entry. When there is no config the entry opens this page, which says
which of the two happened (not installed, or installed with no config found),
what the page would let you do, where it looked, and offers to take a path
instead of making the user go and edit files by hand.

The distinction matters: "dunst is not installed" and "dunst is installed but
there is no dunstrc" need different fixes, and a page that says the wrong one
sends someone looking in the wrong place.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


def state_sentence(name: str, installed: bool) -> str:
    """One sentence a tired person can read at 1am."""
    if not installed:
        return f"{name} is not installed on this machine, so there is no config to edit."
    return (
        f"{name} is installed, but no config file was found, so there is nothing to edit yet."
    )


class MissingPage(QWidget):
    """What the page shows when the tool has no config the app can find."""

    picked = Signal(str)

    def __init__(
        self,
        tool: str,
        title: str,
        state: str,
        purpose: str,
        looked_in: list[str],
        covers: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.tool = tool
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 16, 20, 24)
        box.setSpacing(10)

        heading = QLabel(title)
        heading.setObjectName("pageTitle")
        box.addWidget(heading)

        sentence = QLabel(state)
        sentence.setObjectName("pageBlurb")
        sentence.setWordWrap(True)
        box.addWidget(sentence)

        what = QLabel(purpose)
        what.setWordWrap(True)
        box.addWidget(what)

        if covers:
            box.addWidget(_muted(f"This covers {covers} too."))

        box.addSpacing(6)
        box.addWidget(_muted("It looked in:"))
        for path in looked_in:
            box.addWidget(_mono(path))

        box.addSpacing(10)
        pick = QPushButton("Point it at a file…")
        pick.setObjectName("primaryButton")
        pick.clicked.connect(self._pick)
        box.addWidget(pick)
        box.addWidget(
            _muted(
                "Pick the config wherever it lives; i3paw remembers the path and uses it "
                "from now on."
            )
        )
        box.addStretch(1)

    def _pick(self) -> None:
        chosen, _filter = QFileDialog.getOpenFileName(
            self,
            f"Choose the {self.tool} config",
            str(Path.home()),
        )
        if chosen:
            self.picked.emit(chosen)


def _muted(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet("color: #7f849c;")
    return label


def _mono(text: str) -> QLabel:
    label = QLabel(text)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    label.setStyleSheet("font-family: monospace; color: #a6adc8;")
    return label
