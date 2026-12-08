"""The picom pages, driven offscreen against the fixture."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.schema import picom as schema
from i3paw.tools.i3 import I3Session
from i3paw.tools.picom import PicomSession
from i3paw.tools.polybar import PolybarSession
from i3paw.ui.animations_page import AnimationsPage
from i3paw.ui.picom_page import PicomPage
from i3paw.ui.rules_page import RulesPage
from i3paw.ui.shell import MainWindow
from i3paw.ui.wintypes_page import WintypesPage

from conftest import FIXTURES


def i3_session(tmp_path: Path) -> I3Session:
    folder = tmp_path / "i3"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "i3" / "config", folder / "config")
    shutil.copy(FIXTURES / "i3" / "extra.conf", folder / "extra.conf")
    discovery = Discovery(
        tool="i3", primary=folder / "config", exists=True,
        files=[folder / "config", folder / "extra.conf"],
    )
    return I3Session(discovery, Guard(data_root=tmp_path / "data", git=True))


def picom_session(tmp_path: Path) -> PicomSession:
    folder = tmp_path / "picom"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "picom" / "picom.conf", folder / "picom.conf")
    shutil.copy(FIXTURES / "picom" / "extra-picom.conf", folder / "extra-picom.conf")
    discovery = Discovery(
        tool="picom", primary=folder / "picom.conf", exists=True,
        files=[folder / "picom.conf", folder / "extra-picom.conf"],
    )
    session = PicomSession(discovery, Guard(data_root=tmp_path / "data", git=True))
    session.picom_bin = None
    return session


@pytest.fixture
def window(qapp, tmp_path):
    session = i3_session(tmp_path)
    picom = picom_session(tmp_path)
    win = MainWindow(session, session.guard, picom=picom)
    yield win
    win.close()
    win.deleteLater()


def test_the_window_has_the_four_picom_pages(window):
    titles = [window.sidebar.item(i).text() for i in range(window.sidebar.count())]
    assert "picom" in titles
    assert "Window types" in titles
    assert "Rules" in titles
    assert "Animations" in titles
    assert isinstance(window.picom_page, PicomPage)
    assert isinstance(window.wintypes_page, WintypesPage)
    assert isinstance(window.rules_page, RulesPage)
    assert isinstance(window.animations_page, AnimationsPage)


def test_every_documented_option_has_a_row(window):
    keys = {row.setting.name for row in window.picom_page.rows}
    assert keys == {setting.name for setting in schema.SCALARS}
    assert len(window.picom_page.list_rows) == len(schema.LISTS)


def test_the_wintypes_grid_is_fifteen_by_eight(window):
    assert len(window.wintypes_page.cells) == 15 * 8
    assert ("tooltip", "opacity") in window.wintypes_page.cells


def test_editing_a_cell_stages_one_value_and_plans_one_file(window):
    page = window.wintypes_page
    page.cells[("normal", "opacity")].setText("0.9")
    assert page.is_staged()
    edits = window.plan()
    assert len(edits) == 1
    assert edits[0].path == window.picom.primary
    assert "normal = { opacity = 0.9; };" in edits[0].after


def test_a_staged_option_and_a_staged_cell_land_in_the_same_edit(window):
    row = next(r for r in window.picom_page.rows if r.setting.name == "shadow-opacity")
    row.control.setValue(0.6)
    window.wintypes_page.cells[("normal", "opacity")].setText("0.9")
    edits = window.plan()
    assert len(edits) == 1
    assert "shadow-opacity = 0.6;" in edits[0].after
    assert "normal = { opacity = 0.9; };" in edits[0].after


def test_adding_a_rule_stages_it_and_the_condition_builder_writes_it(window):
    page = window.rules_page
    before = len(page.rules)
    page._add()
    assert len(page.rules) == before + 1
    assert page.is_staged()
    page.editor.set_node(
        __import__("i3paw.schema.conditions", fromlist=["Match"]).Match(
            "class_g", "=", "Firefox"
        )
    )
    page._store()
    edits = window.plan()
    assert len(edits) == 1
    assert 'match = "class_g = \\"Firefox\\"";' in edits[0].after


def test_a_rule_does_not_gain_keys_it_never_set(window):
    page = window.rules_page
    page.list.setCurrentRow(0)
    page._store()
    actions = page.rules[0]["actions"]
    assert actions == {"opacity": "1"}
    assert "dim" not in actions
    assert "blur-opacity" not in actions


def test_the_rules_page_shows_the_condition_it_will_write(window):
    page = window.rules_page
    page.list.setCurrentRow(1)
    assert page.editor.text() == "class_g = \"firefox\""


def test_a_bad_regex_is_shown_before_it_can_be_applied(window):
    page = window.rules_page
    page.list.setCurrentRow(0)
    row = page.editor.children[0]
    row.target.setCurrentText("name")
    row.operator.setCurrentText("~=")
    row.value.setText("[unclosed")
    page._store()
    assert "picom would refuse this" in page.editor.preview.text()
    with pytest.raises(ValueError):
        window.plan()


def test_the_animations_page_only_offers_the_options_the_preset_takes(window):
    page = window.animations_page
    page.list.setCurrentRow(0)
    page.preset.setCurrentText("appear")
    assert set(page.fields) == {"scale", "duration"}
    page.preset.setCurrentText("geometry-change")
    assert set(page.fields) == {"duration"}
    page.preset.setCurrentText("slide-in")
    assert set(page.fields) == {"direction", "duration"}


def test_a_bool_written_as_false_is_not_a_staged_change(window):
    """The fixture writes shadow = false; the cell shows no. That is not an edit."""
    assert window.wintypes_page.cells_changed() == {}
    assert window.staged() == {}


def test_a_picom_edit_is_checked_by_picom_and_not_by_the_i3_session(window):
    """The greyed Apply he hit: a picom edit used to belong to the i3 session.

    With no picom branch in the owner lookup, the whole set fell through to the
    i3 session, which ran `i3 -C` on a picom config, got a parse error, and left
    the review dialog's Apply disabled with a verdict that had nothing to do with
    picom. The owner is the picom session or the button is a lie.
    """
    row = next(r for r in window.picom_page.rows if r.setting.name == "shadow-opacity")
    row.control.setValue(0.6)
    edits = window.plan()
    assert len(edits) == 1
    owner = window._owner(edits)
    assert owner is window.picom, (
        "a picom edit handed to the i3 session is checked with i3 -C, which rejects "
        "a picom config and disables Apply"
    )
    verdicts = [owner.validate_edit(edit) for edit in edits]
    assert all(v.ok for v in verdicts)
    assert verdicts[0].checked_by == "schema"


def test_a_picom_edit_and_a_polybar_edit_are_refused_together(qapp, tmp_path):
    """Two tools with two different checks cannot share one review."""
    session = i3_session(tmp_path)
    picom = picom_session(tmp_path)
    folder = tmp_path / "polybar"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "polybar" / "config.ini", folder / "config.ini")
    polybar = PolybarSession(
        Discovery(tool="polybar", primary=folder / "config.ini", exists=True,
                  files=[folder / "config.ini"]),
        Guard(data_root=tmp_path / "data", git=True),
        restart=lambda: None,
        running=lambda: True,
    )
    win = MainWindow(session, session.guard, picom=picom, polybar=polybar)
    try:
        next(r for r in win.picom_page.rows if r.setting.name == "shadow-opacity").control.setValue(0.6)
        win.polybar_bar_page.rows["height"].control.setText("31")
        assert win.staged() == {"picom": 1, "Polybar": 1}
        with pytest.raises(ValueError, match="picom changes are checked on their own"):
            win.plan()
    finally:
        win.close()
        win.deleteLater()
