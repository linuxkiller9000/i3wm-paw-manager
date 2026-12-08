"""The four custom modules: their keys, and the keys they read in families.

A custom module's keys are not a fixed list. menu-LEVEL-N and hook-N are named
by the section, so the schema declares the family and the page works from the
keys the file actually writes. That is the difference this file tests: a key
like menu-1-3 is a menu item, and a key like bogus in the same section is still
reported as one polybar ignores.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.schema import modules as module_schema
from i3paw.tools.polybar import PolybarSession
from i3paw.ui.polybar_module_page import PolybarModulePage

from conftest import FIXTURES


def custom_session(tmp_path: Path) -> PolybarSession:
    folder = tmp_path / "polybar"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "polybar" / "custom.ini", folder / "config.ini")
    discovery = Discovery(
        tool="polybar", primary=folder / "config.ini", exists=True, files=[folder / "config.ini"]
    )
    return PolybarSession(
        discovery,
        Guard(data_root=tmp_path / "data", git=True),
        restart=lambda: None,
        running=lambda: True,
    )


def test_the_four_custom_types_are_in_the_table_with_their_documented_options():
    for type_value in ("custom/script", "custom/text", "custom/menu", "custom/ipc"):
        found = module_schema.module_for(type_value)
        assert found is not None, type_value
        assert found.settings
    script = module_schema.module_for("custom/script")
    assert {"exec", "exec-if", "tail", "interval", "label"} <= set(script.keys)
    menu = module_schema.module_for("custom/menu")
    assert {"expand-right", "label-open", "format"} <= set(menu.keys)


def test_the_text_modules_content_key_is_there_and_marked_deprecated():
    """The page comments this key out, so it is added by hand rather than guessed."""
    text = module_schema.module_for("custom/text")
    content = module_schema.setting_for(text, "content")
    assert content is not None
    assert content.deprecated
    assert "label" in content.note


def test_a_family_key_resolves_to_the_family_carrying_its_own_name():
    menu = module_schema.module_for("custom/menu")
    found = module_schema.setting_for(menu, "menu-1-3")
    assert found.name == "menu-1-3", "the row must edit the real key, not the pattern"
    assert found.note == "A menu item's text, or the colours of one: menu-LEVEL-N-foreground."
    ipc = module_schema.module_for("custom/ipc")
    assert module_schema.setting_for(ipc, "hook-12").name == "hook-12"
    script = module_schema.module_for("custom/script")
    assert module_schema.setting_for(script, "env-FOO").name == "env-FOO"


def test_a_key_that_only_looks_like_a_family_key_is_not_one():
    script = module_schema.module_for("custom/script")
    assert module_schema.setting_for(script, "env-") is None
    assert module_schema.setting_for(script, "environment") is None
    menu = module_schema.module_for("custom/menu")
    assert module_schema.setting_for(menu, "menu") is None
    assert module_schema.setting_for(menu, "menu-1") is None


def test_a_menu_item_is_not_reported_as_a_key_polybar_ignores(tmp_path):
    session = custom_session(tmp_path)
    assert session.unknown_module_keys("apps") == ["bogus"]


def test_an_environment_variable_is_not_reported_as_a_key_polybar_ignores(tmp_path):
    session = custom_session(tmp_path)
    assert session.unknown_module_keys("updates") == []


def test_a_hook_beyond_the_documented_three_is_not_reported(tmp_path):
    session = custom_session(tmp_path)
    assert session.unknown_module_keys("ipc-thing") == []


def test_the_page_lists_the_menu_items_the_file_writes(qapp, tmp_path):
    page = PolybarModulePage(custom_session(tmp_path))
    names = [page.list.item(i).text().split()[0] for i in range(page.list.count())]
    page.list.setCurrentRow(names.index("apps"))
    assert "menu-1-3" in page.rows
    assert "menu-1-3-exec" in page.rows
    assert page.rows["menu-1-3"].value() == "Firefox"


def test_adding_a_menu_item_stages_one_key_and_writes_it(qapp, tmp_path):
    session = custom_session(tmp_path)
    page = PolybarModulePage(session)
    names = [page.list.item(i).text().split()[0] for i in range(page.list.count())]
    page.list.setCurrentRow(names.index("apps"))
    menu = module_schema.module_for("custom/menu")
    family = menu.families[-1]
    page._stage_new_key(menu, family, "menu-2-0", "Gimp", None)
    assert page.staged_count() == 1
    after = page.plan()[0].after
    assert "menu-2-0 = Gimp" in after
    assert after.count("menu-2-0") == 1


def test_a_key_outside_the_family_is_refused_and_stages_nothing(qapp, tmp_path):
    session = custom_session(tmp_path)
    page = PolybarModulePage(session)
    names = [page.list.item(i).text().split()[0] for i in range(page.list.count())]
    page.list.setCurrentRow(names.index("apps"))
    menu = module_schema.module_for("custom/menu")
    family = menu.families[-1]
    page._stage_new_key(menu, family, "not-a-menu-item", "x", None)
    assert page.staged_count() == 0
    assert "not one of the menu-LEVEL-N keys" in page.status.text()


def test_a_key_already_in_the_section_is_refused(qapp, tmp_path):
    session = custom_session(tmp_path)
    page = PolybarModulePage(session)
    names = [page.list.item(i).text().split()[0] for i in range(page.list.count())]
    page.list.setCurrentRow(names.index("apps"))
    menu = module_schema.module_for("custom/menu")
    family = menu.families[-1]
    page._stage_new_key(menu, family, "menu-0-0", "Other", None)
    assert page.staged_count() == 0
    assert "already in" in page.status.text()


def test_a_plain_label_gets_a_plain_row_and_the_format_gets_the_editor(qapp, tmp_path):
    """label-open = Apps holds no tag and no token, so a palette there would lie."""
    from i3paw.ui.format_editor import FormatEditor
    from i3paw.ui.editors import SettingRow

    page = PolybarModulePage(custom_session(tmp_path))
    names = [page.list.item(i).text().split()[0] for i in range(page.list.count())]
    page.list.setCurrentRow(names.index("apps"))
    assert type(page.rows["label-open"]) is SettingRow
    assert type(page.rows["label-separator"]) is SettingRow
    assert isinstance(page.rows["format"], FormatEditor)


def test_a_script_label_keeps_the_editor_because_it_holds_a_token(qapp, tmp_path):
    from i3paw.ui.format_editor import FormatEditor

    page = PolybarModulePage(custom_session(tmp_path))
    names = [page.list.item(i).text().split()[0] for i in range(page.list.count())]
    page.list.setCurrentRow(names.index("updates"))
    assert isinstance(page.rows["label"], FormatEditor)


def test_no_key_is_drawn_in_two_families(qapp, tmp_path):
    """menu-*-* also covers menu-0-0-exec, so the families must claim it once."""
    page = PolybarModulePage(custom_session(tmp_path))
    names = [page.list.item(i).text().split()[0] for i in range(page.list.count())]
    page.list.setCurrentRow(names.index("apps"))
    drawn = list(page.rows)
    assert drawn.count("menu-0-0-exec") == 1
    # every row in the layout is one this page reads edits from
    assert len(drawn) == len(set(drawn))
    menu = module_schema.module_for("custom/menu")
    keys = ["menu-0-0", "menu-0-0-exec", "menu-1-3", "menu-1-3-exec"]
    families = dict(
        (family.name, present) for family, present in module_schema.family_keys(menu, keys)
    )
    assert families["menu-*-*-exec"] == ["menu-0-0-exec", "menu-1-3-exec"]
    assert families["menu-*-*"] == ["menu-0-0", "menu-1-3"]
