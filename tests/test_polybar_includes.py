"""Includes: the config is the file plus everything it pulls in, however deep.

polybar replaces an include-file directive with the file's contents, and an
included file may include more, so a session that reads one level shows a
config polybar never sees. These tests use a fixture whose modules are two
files deep, plus a directory include and an include that points at nothing.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.tools.polybar import PolybarSession

from conftest import FIXTURES


def include_session(tmp_path: Path) -> PolybarSession:
    folder = tmp_path / "polybar"
    shutil.copytree(FIXTURES / "polybar" / "includes", folder)
    discovery = Discovery(
        tool="polybar",
        primary=folder / "config.ini",
        exists=True,
        files=[folder / "config.ini"],
    )
    return PolybarSession(
        discovery,
        Guard(data_root=tmp_path / "data", git=True),
        restart=lambda: None,
        running=lambda: True,
    )


def test_a_module_two_includes_deep_is_part_of_the_config(tmp_path):
    session = include_session(tmp_path)
    assert "cpu" in session.modules()
    assert "clock" in session.modules(), "more.ini is included by modules.ini"
    assert "battery" in session.modules(), "extra/ is included as a directory"
    assert "memory" in session.modules()


def test_the_module_knows_which_file_it_lives_in(tmp_path):
    session = include_session(tmp_path)
    assert session.module_owner("clock").name == "more.ini"
    assert session.module_owner("cpu").name == "modules.ini"
    assert session.module_owner("nothing") is None


def test_an_edit_to_an_included_module_is_written_in_its_own_file(tmp_path):
    session = include_session(tmp_path)
    edit = session.plan_module_options("clock", {"time": "%H:%M:%S"})
    assert edit.path.name == "more.ini"
    assert edit.before == (tmp_path / "polybar" / "more.ini").read_text()
    assert "time = %H:%M:%S" in edit.after
    assert "time = %H:%M:%S" not in (tmp_path / "polybar" / "config.ini").read_text()


def test_removing_an_included_module_edits_the_file_that_defines_it(tmp_path):
    session = include_session(tmp_path)
    edit = session.plan_remove_module("battery")
    assert edit.path.name == "one.ini"
    assert "[module/battery]" not in edit.after


def test_every_directive_is_reported_with_what_it_resolved_to(tmp_path):
    session = include_session(tmp_path)
    found = {(include.source.name, include.key, include.written) for include in session.includes()}
    assert ("config.ini", "include-file", "modules.ini") in found
    assert ("config.ini", "include-file", "nowhere.ini") in found
    assert ("config.ini", "include-directory", "extra") in found
    assert ("modules.ini", "include-file", "more.ini") in found


def test_an_include_that_points_at_nothing_is_marked_and_not_guessed(tmp_path):
    session = include_session(tmp_path)
    missing = [include for include in session.includes() if include.missing]
    assert [include.written for include in missing] == ["nowhere.ini"]
    assert missing[0].resolved == ()


def test_a_directory_include_lists_its_files_in_name_order(tmp_path):
    session = include_session(tmp_path)
    folder = [i for i in session.includes() if i.key == "include-directory"][0]
    assert [path.name for path in folder.resolved] == ["one.ini", "two.ini"]
    assert folder.loaded
    assert folder.sections == 2


def test_nothing_is_left_unloaded_because_the_session_follows_them_all(tmp_path):
    session = include_session(tmp_path)
    assert session.unloaded_includes() == []


def test_a_new_include_is_appended_to_the_file_being_edited(tmp_path):
    session = include_session(tmp_path)
    edit = session.plan_add_include("include-file", "colours.ini")
    assert edit.path.name == "config.ini"
    assert edit.after.rstrip().endswith("include-file = colours.ini")


def test_the_same_include_twice_is_refused(tmp_path):
    session = include_session(tmp_path)
    with pytest.raises(ValueError, match="already has include-file = modules.ini"):
        session.plan_add_include("include-file", "modules.ini")


def test_removing_an_include_leaves_the_file_it_named_alone(tmp_path):
    session = include_session(tmp_path)
    include = [i for i in session.includes() if i.written == "extra"][0]
    edit = session.plan_remove_include(include)
    assert edit.path.name == "config.ini"
    assert "include-directory = extra" not in edit.after
    assert "include-file = modules.ini" in edit.after
    assert (tmp_path / "polybar" / "extra" / "one.ini").is_file()


def test_a_file_that_includes_itself_is_loaded_once_and_reported(tmp_path):
    session = include_session(tmp_path)
    session.paths = [tmp_path / "polybar" / "loop.ini"]
    session.load()
    assert session.modules() == ["loop"], "the cycle is not followed round"
    loop = [include for include in session.includes() if include.cycle]
    assert loop and loop[0].written == "loop.ini"
    with pytest.raises(ValueError, match="includes itself"):
        session.plan_remove_include(loop[0])


def test_the_page_shows_one_row_per_directive(qapp, tmp_path):
    from i3paw.ui.polybar_includes_page import PolybarIncludesPage

    session = include_session(tmp_path)
    page = PolybarIncludesPage(session)
    # one row per directive, plus the stretch
    assert page.column.count() == len(session.includes()) + 1
    assert not page.is_staged()


def test_the_page_says_which_include_points_at_nothing(qapp, tmp_path):
    from i3paw.ui.polybar_includes_page import PolybarIncludesPage

    session = include_session(tmp_path)
    missing = [include for include in session.includes() if include.missing][0]
    assert PolybarIncludesPage.describe(missing) == "not found: nothing is read from it"


def test_the_page_describes_a_loaded_include_by_what_it_contains(qapp, tmp_path):
    from i3paw.ui.polybar_includes_page import PolybarIncludesPage

    session = include_session(tmp_path)
    folder = [i for i in session.includes() if i.key == "include-directory"][0]
    assert PolybarIncludesPage.describe(folder) == "one.ini, two.ini: 2 sections"


def test_adding_an_include_through_the_page_stages_one_line(qapp, tmp_path):
    from i3paw.ui.polybar_includes_page import PolybarIncludesPage

    page = PolybarIncludesPage(include_session(tmp_path))
    page.kind.setCurrentIndex(0)
    page.path.setText("colours.ini")
    page.add()
    assert page.staged_count() == 1
    assert page.plan()[0].after.rstrip().endswith("include-file = colours.ini")


def test_the_removal_confirmation_names_the_directive_and_the_file(qapp, tmp_path):
    from i3paw.ui.polybar_includes_page import PolybarIncludesPage

    session = include_session(tmp_path)
    page = PolybarIncludesPage(session)
    include = [i for i in session.includes() if i.written == "modules.ini"][0]
    message = page.remove_message(include)
    assert "include-file = modules.ini" in message
    assert "from config.ini" in message
    assert "left where it is" in message
