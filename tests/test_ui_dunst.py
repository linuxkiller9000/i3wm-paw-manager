"""The notifications page, driven offscreen against the dunst fixture.

The fixture is shaped like a config written a few dunst versions ago: it sets
markup, alignment and icon_position in [global], and frame_width inside an
urgency section. Those are the cases the page has to name rather than hide.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.schema import dunst as schema
from i3paw.tools.dunst import DunstSession
from i3paw.ui.dunst_page import DunstPage

from conftest import FIXTURES


def session(tmp_path: Path) -> DunstSession:
    folder = tmp_path / "dunst"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "dunst" / "dunstrc", folder / "dunstrc")
    drop = folder / "dunstrc.d"
    drop.mkdir(exist_ok=True)
    for name in ("10-font", "50-timeout"):
        shutil.copy(FIXTURES / "dunst" / "dunstrc.d" / name, drop / name)
    discovery = Discovery(
        tool="dunst",
        primary=folder / "dunstrc",
        exists=True,
        files=[folder / "dunstrc", drop / "10-font", drop / "50-timeout"],
    )
    return DunstSession(
        discovery,
        Guard(data_root=tmp_path / "data", git=True),
        reload=lambda: None,
        running=lambda: True,
    )


def test_every_section_dunst_reads_has_its_rows(qapp, tmp_path):
    page = DunstPage(session(tmp_path))
    sections = {section for section, _key in page.rows}
    assert "global" in sections
    assert "experimental" in sections
    assert {"urgency_low", "urgency_normal", "urgency_critical"} <= sections
    assert len([key for section, key in page.rows if section == "global"]) == len(schema.GLOBAL)
    assert not page.is_staged()


def test_a_quoted_colour_is_shown_as_dunst_reads_it(qapp, tmp_path):
    page = DunstPage(session(tmp_path))
    assert page.rows[("urgency_normal", "background")].value() == "#285577"


def test_a_key_the_current_dunst_ignores_is_named_on_the_page(qapp, tmp_path):
    page = DunstPage(session(tmp_path))
    notes = []
    for index in range(page.column.count()):
        widget = page.column.itemAt(index).widget()
        text = getattr(widget, "text", None)
        if callable(text) and "not read by this dunst" in text():
            notes.append(text())
    assert notes, "the page should say what it is not reading"
    text = notes[0]
    assert "markup" in text and "rule" in text
    assert "[urgency_critical] frame_width" in text


def test_a_staged_setting_becomes_one_edit_in_the_file_that_decides_it(qapp, tmp_path):
    page = DunstPage(session(tmp_path))
    row = page.rows[("urgency_normal", "timeout")]
    row.control.setText("25")
    row._emit()
    assert page.staged_count() == 1
    edits = page.plan()
    assert len(edits) == 1
    assert edits[0].path.name == "50-timeout"
    assert "timeout = 25" in edits[0].after


def test_the_page_says_which_settings_are_staged(qapp, tmp_path):
    page = DunstPage(session(tmp_path))
    row = page.rows[("global", "gap_size")]
    row.control.setValue(6)  # a length is a spin box
    row._emit()
    assert "global gap_size" in page.status.text()


def test_the_page_says_when_dunst_is_not_the_daemon_running(qapp, tmp_path):
    note = "dunst is not running; mako is."
    page = DunstPage(session(tmp_path), daemon_summary=lambda: note)
    assert page.daemon_note.text() == note
    assert not page.daemon_note.isHidden(), "the page has no window, so this is the check"


def test_the_page_says_nothing_when_dunst_is_running(qapp, tmp_path):
    page = DunstPage(session(tmp_path), daemon_summary=lambda: "")
    assert page.daemon_note.text() == ""
    assert page.daemon_note.isHidden()
