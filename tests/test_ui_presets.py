"""The Looks page and the diff dialog, rendered offscreen.

The page's job is to show the truth before anything is written: the keys, from
what to what, and the entries that will not land. So these tests read the page
and the dialog as text, the way a person would.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.presets import store
from i3paw.ui.presets_page import PresetsPage

from test_presets_looks import adapters_for, copy_fixtures


@pytest.fixture
def page(qapp, tmp_path):
    where = tmp_path / "configs"
    where.mkdir()
    copy_fixtures(where)
    adapters = adapters_for(where)
    made = PresetsPage(adapters, Guard(data_root=tmp_path / "data", git=False),
                       font_reason=lambda family: None,
                       gate=adapters["gtk"].session.gate)
    yield made, where
    made.deleteLater()


def test_the_page_lists_the_seven_shipped_looks(page):
    made, _where = page
    assert made.list.count() == 7
    # file order: catppuccin-latte.toml sorts before catppuccin-mocha.toml
    assert [made.list.item(i).text() for i in range(3)] == [
        "Catppuccin Latte", "Catppuccin Mocha", "Flat",
    ]


def test_the_page_says_a_look_is_not_an_undo(page):
    made, _where = page
    blurb = made.findChildren(type(made.description))[1]
    assert "not an undo" in blurb.text()


def test_selecting_a_look_says_what_it_touches(page):
    made, _where = page
    made.select_look("nord")
    assert made.heading.text() == "Nord"
    assert "in i3" in made.summary.text()
    assert made.outcome is not None and made.outcome.changed


def test_leaving_a_component_out_keeps_its_entries_out_of_the_plan(page):
    made, _where = page
    made.select_look("nord")
    before = {plan.adapter for plan in made.outcome.plans}
    made.toggle_component("picom", False)
    after = {plan.adapter for plan in made.outcome.plans}
    assert "picom" in before and "picom" not in after
    assert any("Picom" in str(skip) or "picom" in str(skip) for skip in made.outcome.skipped)


def test_the_review_carries_the_diff_and_the_coverage_table(page):
    made, _where = page
    made.select_look("catppuccin-mocha")
    result = made.review()
    assert result.ok
    table = result.table()
    assert "The window manager" in table
    assert "corner-radius" in result.diff
    dialog = made.open_review()
    text = dialog.body.toPlainText()
    assert "The bar" in text and "---" in text
    assert dialog.apply_button.isEnabled()


def test_applying_from_the_page_writes_every_file_and_keeps_a_bak(page):
    made, where = page
    config = where / "home" / ".config" / "i3" / "config"
    made.select_look("flat")
    original = config.read_text(encoding="utf-8")
    made.apply_look()
    assert made.status.text().startswith("applied")
    assert config.read_text(encoding="utf-8") != original
    assert Path(str(config) + ".bak").read_text(encoding="utf-8") == original
