"""The format editor: text first, palette inserts at the cursor, unknown tags marked."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.schema import modules as module_schema
from i3paw.tools.polybar import PolybarSession
from i3paw.ui.editors import SettingRow
from i3paw.ui.format_editor import FormatEditor
from i3paw.ui.polybar_module_page import PolybarModulePage

from conftest import FIXTURES


def session(tmp_path: Path) -> PolybarSession:
    folder = tmp_path / "polybar"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "polybar" / "config.ini", folder / "config.ini")
    discovery = Discovery(
        tool="polybar", primary=folder / "config.ini", exists=True, files=[folder / "config.ini"]
    )
    return PolybarSession(
        discovery,
        Guard(data_root=tmp_path / "data", git=True),
        restart=lambda: None,
        running=lambda: True,
    )


@pytest.fixture
def cpu_editor(qapp):
    cpu = module_schema.BY_NAME["cpu"]
    return FormatEditor(cpu, module_schema.option(cpu, "format"), "<label> <ramp-coreload>")


@pytest.fixture
def page(qapp, tmp_path):
    return PolybarModulePage(session(tmp_path))


def test_the_palette_offers_exactly_the_tags_the_module_documents(cpu_editor):
    documented = module_schema.documented_tags(module_schema.BY_NAME["cpu"])
    assert tuple(cpu_editor.tag_buttons) == documented
    assert "ramp-coreload" in cpu_editor.tag_buttons
    assert "nonsense" not in cpu_editor.tag_buttons


def test_a_tag_is_inserted_at_the_cursor_and_nothing_else_moves(cpu_editor):
    cursor = cpu_editor.edit.textCursor()
    cursor.setPosition(len("<label>"))
    cpu_editor.edit.setTextCursor(cursor)
    cpu_editor.insert("bar-load")
    assert cpu_editor.text() == "<label><bar-load> <ramp-coreload>", (
        "the tag lands where the cursor was and the rest of the string is untouched"
    )
    assert cpu_editor.is_staged()


def test_a_tag_the_module_does_not_document_is_marked_and_kept(cpu_editor):
    cpu_editor.edit.setPlainText("<label> <nonsense>")
    assert cpu_editor.text() == "<label> <nonsense>", "it is not taken out of the string"
    assert cpu_editor.unknown() == ("nonsense",)
    assert len(cpu_editor.edit.extraSelections()) == 1, "one mark, on the unknown tag"
    assert "<nonsense>" in cpu_editor.marked.text()


def test_an_unknown_tag_can_still_be_staged(cpu_editor):
    cpu_editor.edit.setPlainText("<label> <nonsense>")
    assert cpu_editor.is_staged()
    assert cpu_editor.value() == "<label> <nonsense>"


def test_a_strftime_key_is_a_plain_row_not_a_format_editor(page):
    names = [page.list.item(i).text().split()[0] for i in range(page.list.count())]
    page.list.setCurrentRow(names.index("date"))
    assert isinstance(page.rows["format"], FormatEditor), "format is a polybar string"
    for key in ("date", "date-alt", "time", "time-alt"):
        assert isinstance(page.rows[key], SettingRow), key


def test_a_format_change_on_the_page_is_staged_as_one_key(page):
    editor = page.rows["format"]
    assert isinstance(editor, FormatEditor)
    cursor = editor.edit.textCursor()
    cursor.setPosition(0)
    editor.edit.setTextCursor(cursor)
    editor.insert("label")
    assert page.option_changes() == {"format": "<label><label> <ramp-coreload>"}
    edits = page.plan()
    assert "format = <label><label> <ramp-coreload>" in edits[0].after
