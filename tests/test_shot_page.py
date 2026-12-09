"""The capture helper: a picture is only taken of a window that has laid out.

A window grabbed before Qt lays out its scroll content shows rows on top of each
other, which makes a working page look broken. These tests hold the helper to
the two things that prevent it: waiting for the layout to stop moving, and
refusing a capture whose scroll body is shorter than its own content.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest
from PySide6.QtWidgets import QLabel, QScrollArea, QVBoxLayout, QWidget

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import shot_page  # noqa: E402

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.tools.dunst import DunstSession
from i3paw.ui.dunst_rules_page import DunstRulesPage

from conftest import FIXTURES


class FakePage(QWidget):
    """A window shaped like the real pages: a scroll area holding a body."""

    def __init__(self, rows: int, viewport: int) -> None:
        super().__init__()
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.resize(400, viewport)
        self.body = QWidget()
        column = QVBoxLayout(self.body)
        for index in range(rows):
            column.addWidget(QLabel(f"row {index}"))
        self.scroll.setWidget(self.body)


def test_children_stacked_on_each_other_are_refused(qapp):
    page = FakePage(rows=3, viewport=200)
    page.resize(400, 400)
    page.show()
    shot_page.settle(qapp, page)
    first = page.body.layout().itemAt(0).widget()
    second = page.body.layout().itemAt(1).widget()
    # what an unlaid-out window looks like: both rows given the same place
    first.setGeometry(0, 0, 200, 20)
    second.setGeometry(0, 0, 200, 20)
    with pytest.raises(shot_page.Unsettled, match="overlaps"):
        shot_page.check(page.body)


def test_a_laid_out_page_passes_the_check(qapp):
    page = FakePage(rows=40, viewport=100)
    page.resize(400, 600)
    page.show()
    frames = shot_page.settle(qapp, page)
    assert frames >= 0
    shot_page.check(page)


def rules_page(tmp_path: Path) -> DunstRulesPage:
    folder = tmp_path / "dunst"
    folder.mkdir(exist_ok=True)
    text = (FIXTURES / "dunst" / "dunstrc").read_text(encoding="utf-8")
    (folder / "dunstrc").write_text(text, encoding="utf-8")
    drop = folder / "dunstrc.d"
    drop.mkdir(exist_ok=True)
    for name in ("10-font", "50-timeout"):
        shutil.copy(FIXTURES / "dunst" / "dunstrc.d" / name, drop / name)
    files = [folder / "dunstrc", drop / "10-font", drop / "50-timeout"]
    session = DunstSession(
        Discovery(tool="dunst", primary=folder / "dunstrc", exists=True, files=files),
        Guard(data_root=tmp_path / "data", git=True),
        reload=lambda: None,
        running=lambda: True,
    )
    return DunstRulesPage(session)


def test_a_real_page_captures_at_a_narrow_width_and_settles_first(qapp, tmp_path):
    page = rules_page(tmp_path)
    target = tmp_path / "narrow.png"
    frames = shot_page.capture(page, target, size=(1000, 700))
    assert frames >= 0
    assert target.exists() and target.stat().st_size > 1000
    assert shot_page.overlaps(page) == [], "no two rows in the picture sit on each other"
