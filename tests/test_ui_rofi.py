"""The launcher page, driven offscreen against the rofi fixture.

The page has to say three things plainly: what rofi reads, which values come
from somewhere else (``*``, an inherited widget, a line above ``@theme``), and
what the check does not cover. These tests are about that.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from i3paw.config.backup import Guard
from i3paw.schema import rofi as schema
from i3paw.tools.rofi import RofiSession, discover_rofi
from i3paw.ui.rofi_page import RofiPage

from conftest import FIXTURES


def session(tmp_path: Path, *, families=None) -> RofiSession:
    home = tmp_path / "home"
    rofi = home / ".config" / "rofi"
    rofi.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / "rofi" / "config.rasi", rofi / "config.rasi")
    (rofi / "themes").mkdir(exist_ok=True)
    shutil.copy(
        FIXTURES / "rofi" / "themes" / "gruvbox-dark-faded.rasi",
        rofi / "themes" / "gruvbox-dark-faded.rasi",
    )
    discovery = discover_rofi(home=str(home), env={"HOME": str(home)})
    return RofiSession(
        discovery,
        Guard(data_root=tmp_path / "data", git=True),
        binary=None,
        families=families if families is not None else {"dejavu sans"},
        env={"HOME": str(home)},
        home=str(home),
    )


def texts(page: RofiPage) -> list[str]:
    out = []
    for index in range(page.column.count()):
        widget = page.column.itemAt(index).widget()
        text = getattr(widget, "text", None)
        if callable(text):
            out.append(text())
    return out


def test_every_widget_rofi_documents_has_its_rows(qapp, tmp_path):
    page = RofiPage(session(tmp_path))
    selectors = {selector for selector, _key in page.rows}
    assert selectors == set(schema.widget_names())
    assert len([key for selector, key in page.rows if selector == "window"]) == len(
        schema.widget("window").all
    )
    assert not page.is_staged()


def test_a_value_is_shown_the_way_rofi_reads_it(qapp, tmp_path):
    page = RofiPage(session(tmp_path))
    # the file quotes the font; rofi's own value has no quotes
    assert page.rows[("window", "font")].value() == "Inter 11"
    assert page.rows[("window", "width")].value() == "640px"
    assert page.rows[("listview", "lines")].value() == "8"


def test_a_font_that_is_not_installed_is_named_beside_its_row(qapp, tmp_path):
    page = RofiPage(session(tmp_path))
    assert "not installed" in page.rows[("element-text", "font")].badge.text()
    page = RofiPage(session(tmp_path, families={"dejavu sans", "inter"}))
    assert page.rows[("window", "font")].badge.text() == ""


def test_the_page_says_what_the_check_covers_and_what_it_does_not(qapp, tmp_path):
    page = RofiPage(session(tmp_path))
    note = page.gate_note.text()
    assert "not installed" in note
    assert "cannot catch" in note


def test_the_page_says_the_modi_are_not_edited_here(qapp, tmp_path):
    page = RofiPage(session(tmp_path))
    assert "drun,run,window" in page.behaviour_note.text()
    assert "does not write" in page.behaviour_note.text()


def test_the_page_names_a_property_rofi_will_not_read(qapp, tmp_path):
    page = RofiPage(session(tmp_path))
    session_object = page.session
    path = session_object.primary
    path.write_text(
        path.read_text(encoding="utf-8").replace("    lines: 8;", "    lines: 8;\n    widht: 4px;"),
        encoding="utf-8",
    )
    session_object.load()
    page.reload()
    assert any("widht" in text for text in texts(page))


def test_a_staged_row_becomes_one_edit_in_the_file_that_decides_it(qapp, tmp_path):
    page = RofiPage(session(tmp_path))
    row = page.rows[("window", "width")]
    row.control.setText("720px")
    row._emit()
    assert page.staged_count() == 1
    assert "window width" in page.status.text()
    edits = page.plan()
    assert len(edits) == 1
    assert edits[0].path.name == "config.rasi"
    assert "width: 720px;" in edits[0].after


def test_a_staged_change_to_the_theme_goes_to_the_theme_file(qapp, tmp_path):
    page = RofiPage(session(tmp_path))
    row = page.rows[("listview", "cycle")]
    row.control.setCurrentText("false")
    row._emit()
    edits = page.plan()
    assert len(edits) == 1
    assert edits[0].path.name == "gruvbox-dark-faded.rasi"


def test_the_page_works_on_a_copy_and_never_on_a_real_config(qapp, tmp_path):
    """HOME is the sandbox the suite sets up; the rofi file is inside it."""
    page = RofiPage(session(tmp_path))
    primary = page.session.primary
    assert str(primary).startswith(str(tmp_path))
    assert str(primary) != str(Path.home() / ".config" / "rofi" / "config.rasi")
