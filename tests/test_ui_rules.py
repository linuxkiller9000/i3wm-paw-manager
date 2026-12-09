"""The rules page: the rule sections, and the two halves of the one you picked.

Order is the rule in dunst, so the list keeps the file's order, and the fields of
the selected rule are split into the filters that decide whether it applies and
the keys that change the notification. The page is also where a rule that matches
everything is named as such, because that is the mistake this page can prevent.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QMessageBox

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.schema import dunst as schema
from i3paw.tools.dunst import DunstSession
from i3paw.ui.dunst_rules_page import DunstRulesPage

from conftest import FIXTURES


def rules_page(tmp_path: Path, *, extra: str = "") -> DunstRulesPage:
    folder = tmp_path / "dunst"
    folder.mkdir(exist_ok=True)
    text = (FIXTURES / "dunst" / "dunstrc").read_text(encoding="utf-8")
    (folder / "dunstrc").write_text(text + extra, encoding="utf-8")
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


def headings(page: DunstRulesPage) -> list[str]:
    out = []
    for index in range(page.column.count()):
        widget = page.column.itemAt(index).widget()
        if isinstance(widget, QLabel):
            out.append(widget.text())
    return out


def row_index(page: DunstRulesPage, name: str) -> int:
    for index in range(page.column.count()):
        widget = page.column.itemAt(index).widget()
        if widget is page.rows[(page.rule, name)]:
            return index
    return -1


def listed(page: DunstRulesPage) -> list[str]:
    return [page.list.item(i).data(Qt.UserRole) for i in range(page.list.count())]


def select(page: DunstRulesPage, name: str) -> None:
    page.list.setCurrentRow(listed(page).index(name))


# -- the list -------------------------------------------------------------
def test_the_rules_are_listed_in_the_order_dunst_applies_them(qapp, tmp_path):
    page = rules_page(tmp_path)
    assert listed(page) == ["ignore-volume", "spotify"]


def test_each_rule_says_how_many_filters_it_has(qapp, tmp_path):
    page = rules_page(tmp_path)
    assert page.list.item(0).text() == "ignore-volume  (1 filter)"
    assert page.list.item(1).text() == "spotify  (2 filters)"


def test_a_rule_with_no_filter_says_so_in_the_list(qapp, tmp_path):
    page = rules_page(tmp_path, extra="\n[everything]\n    timeout = 5\n")
    assert page.list.item(2).text() == "everything  (matches everything)"


def test_a_rule_with_nothing_in_it_says_so_in_the_list(qapp, tmp_path):
    page = rules_page(tmp_path, extra="\n[empty]\n")
    assert page.list.item(2).text() == "empty  (no settings yet)"


def test_a_config_with_no_rules_says_what_a_rule_is(qapp, tmp_path):
    page = rules_page(tmp_path)
    page.session.rules = lambda: []
    page.reload()
    assert page.title.text() == "No rules"
    assert "a section with a name of its own" in page.blurb.text()


# -- the fields of the selected rule --------------------------------------
def test_the_filters_come_before_what_the_rule_changes(qapp, tmp_path):
    page = rules_page(tmp_path)
    select(page, "spotify")
    assert page.rule == "spotify"
    assert page.title.text() == "[spotify]"
    order = headings(page)
    assert order[0] == "Filters"
    assert order[1] == "What it changes"
    assert row_index(page, "appname") < row_index(page, "format")


def test_a_rule_offers_every_field_dunst_reads_in_a_rule(qapp, tmp_path):
    page = rules_page(tmp_path)
    select(page, "spotify")
    for name in schema.MATCH_FIELDS + schema.SET_FIELDS:
        assert (page.rule, name) in page.rows, name


def test_a_field_the_rule_sets_shows_the_value_the_file_has(qapp, tmp_path):
    page = rules_page(tmp_path)
    select(page, "spotify")
    assert page.rows[("spotify", "appname")].value() == "Spotify"
    assert page.rows[("spotify", "timeout")].value() is None


def test_a_rule_with_no_filter_says_it_matches_everything(qapp, tmp_path):
    page = rules_page(tmp_path, extra="\n[everything]\n    timeout = 5\n")
    select(page, "everything")
    assert "no filter" in page.status.text()


# -- staging --------------------------------------------------------------
def test_a_changed_field_is_staged_and_planned_for_the_file_that_decides_it(qapp, tmp_path):
    page = rules_page(tmp_path)
    select(page, "spotify")
    page.rows[("spotify", "appname")].control.setText("Spotify Free")
    assert page.changes() == {"spotify appname": "Spotify Free"}
    assert page.is_staged()
    assert page.summary() == "1 rule setting"
    edits = page.plan()
    assert [edit.path.name for edit in edits] == ["dunstrc"]
    assert "Spotify Free" in edits[0].after


def test_a_new_rule_is_staged_with_its_name_and_nothing_else(qapp, tmp_path):
    page = rules_page(tmp_path)
    page.new_name.setText("thunderbird")
    page.create()
    assert page.pending == ("create", "thunderbird")
    assert page.is_staged()
    assert page.summary() == "create rule [thunderbird]"
    assert page.plan()[0].after.rstrip().endswith("[thunderbird]")


def test_a_rule_name_that_is_taken_is_refused_on_the_page(qapp, tmp_path):
    page = rules_page(tmp_path)
    page.new_name.setText("spotify")
    page.create()
    assert page.pending is None
    assert not page.is_staged()
    assert "already a [spotify]" in page.status.text()


def test_removing_a_rule_asks_first_and_names_the_section(qapp, tmp_path, monkeypatch):
    page = rules_page(tmp_path)
    select(page, "spotify")
    message = page.remove_message()
    assert "[spotify]" in message
    assert "4 settings" in message
    assert ".bak" in message
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No)
    page.remove()
    assert not page.is_staged()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    page.remove()
    assert page.pending == ("remove", "spotify")
    assert page.plan()[0].after.count("[spotify]") == 0


def test_switching_rules_with_a_staged_change_is_refused(qapp, tmp_path):
    page = rules_page(tmp_path)
    select(page, "spotify")
    page.rows[("spotify", "appname")].control.setText("Other")
    select(page, "ignore-volume")
    assert page.rule == "spotify"
    assert "Apply or discard" in page.status.text()
    assert page.changes() == {"spotify appname": "Other"}


# -- inside the window ----------------------------------------------------
def test_the_window_has_a_rules_page_and_the_header_names_the_dunst_files(qapp, tmp_path):
    from test_ui_header import show, window

    win = window(tmp_path)
    text = show(win, "Notification rules")
    assert text.startswith(str(tmp_path / "dunst" / "dunstrc"))
    assert "10-font" in win.path_label.toolTip()


def test_two_staged_notification_pages_are_refused_by_name(qapp, tmp_path):
    from test_ui_header import show, window

    win = window(tmp_path)
    win.dunst_page.rows[("global", "frame_width")].control.setValue(9)
    show(win, "Notification rules")
    win.dunst_rules_page.rows[("ignore-volume", "appname")].control.setText("Other")
    with pytest.raises(ValueError) as caught:
        win.plan()
    message = str(caught.value)
    assert "Notifications" in message
    assert "Notification rules" in message


# -- the order is editable on the page ------------------------------------------


def test_the_page_says_what_the_selected_rule_matches(qapp, tmp_path):
    page = rules_page(tmp_path)
    page.list.setCurrentRow(0)
    assert page.matches.text() == "Matches when the application is volume."


def test_moving_the_first_rule_down_is_staged_for_its_file(qapp, tmp_path):
    page = rules_page(tmp_path)
    page.list.setCurrentRow(0)
    assert page.up_button.isEnabled() is False, "the first rule has nowhere to go up to"
    page.down_button.click()
    assert page.pending == ("move", "ignore-volume")
    assert page.pending_edit.summary == "[ignore-volume] moved down"
    assert "Staged" in page.status.text()
    assert [edit.path.name for edit in page.plan()] == ["dunstrc"]


def test_moving_the_last_rule_down_is_refused_by_the_page(qapp, tmp_path):
    page = rules_page(tmp_path)
    page.list.setCurrentRow(1)
    assert page.down_button.isEnabled() is False, "the last rule has nowhere to go down to"
