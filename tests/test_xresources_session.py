"""The X resources session: one file, one merge, and three honest refusals."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.tools.xresources import (
    XresourcesSession,
    cpp_check,
    merge_command,
)

from conftest import fixture_text


def make_session(tmp_path: Path, *, merge=None, query=None, env=None, preprocess=None) -> XresourcesSession:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    path = home / ".Xresources"
    if not path.exists():
        shutil.copy(Path(__file__).parent / "fixtures" / "xresources" / "Xresources", path)
    discovery = Discovery("xterm", path, True, [path], [path])
    return XresourcesSession(
        discovery,
        Guard(data_root=tmp_path / "data", git=True),
        merge=merge or (lambda p: None),
        query=query or (lambda: "Xft.dpi:\t144\n"),
        preprocess=preprocess or (lambda p: (True, "not checked here")),
        env=env if env is not None else {"HOME": str(home), "DISPLAY": ":0"},
        home=home,
    )


def test_the_file_is_read_and_the_values_are_there(tmp_path):
    session = make_session(tmp_path)
    assert session.value("Xft.dpi") == "96"
    assert session.value("Xcursor.size") == "24"
    assert session.value("XTerm*background") == "#282828"
    assert session.value("Xft.not.a.key") is None


def test_a_schema_entry_can_be_read_as_well_as_a_name(tmp_path):
    from i3paw.schema import xresources as schema

    session = make_session(tmp_path)
    assert session.value(schema.BY_KEY["Xft.dpi"]) == "96"
    assert session.source(schema.BY_KEY["Xft.dpi"]) == session.primary


def test_an_edit_goes_to_the_file_that_holds_the_key(tmp_path):
    session = make_session(tmp_path)
    result = session.plan_changes({"Xft.dpi": "144"})
    assert len(result.edits) == 1
    assert "Xft.dpi:\t144" in result.edits[0].after
    assert "XTerm*background" in result.edits[0].after


def test_one_edit_carries_every_staged_resource(tmp_path):
    session = make_session(tmp_path)
    edit = session.plan_changes({"Xft.dpi": "144", "Xcursor.size": "32"}).edits[0]
    assert "Xft.dpi:\t144" in edit.after
    assert "Xcursor.size:\t32" in edit.after


def test_a_resource_that_is_not_a_colour_is_refused(tmp_path):
    session = make_session(tmp_path)
    with pytest.raises(ValueError):
        session.plan_changes({"XTerm*color0": "black"})


def test_an_unknown_resource_is_refused(tmp_path):
    session = make_session(tmp_path)
    with pytest.raises(KeyError):
        session.plan_changes({"Xft.magic": "1"})


def test_the_validation_says_cpp_is_the_second_half_of_the_check(tmp_path):
    session = make_session(tmp_path)
    edit = session.plan_changes({"Xft.dpi": "144"}).edits[0]
    verdict = session.validate_edit(edit)
    assert verdict.ok
    assert "cpp" in verdict.checked_by
    assert "xrdb" in verdict.message


def test_a_file_cpp_refuses_fails_the_validation(tmp_path):
    session = make_session(tmp_path, preprocess=lambda path: (False, "nope.h: No such file"))
    edit = session.plan_changes({"Xft.dpi": "144"}).edits[0]
    with pytest.raises(ValueError):
        session._validator(edit)(edit.after.encode("utf-8"))


def test_apply_writes_the_file_and_merges_it(tmp_path):
    calls: list[str] = []
    session = make_session(tmp_path, merge=calls.append)
    edit = session.plan_changes({"Xft.dpi": "144"}).edits[0]
    result = session.apply([edit])
    assert result.ok, result.reason
    assert calls and calls[0] == session.primary
    assert "Xft.dpi:\t144" in session.primary.read_text(encoding="utf-8")
    assert Path(str(session.primary) + ".bak").exists()


def test_the_merge_is_xrdb_merge_and_never_load():
    assert merge_command("/home/x/.Xresources") == ["xrdb", "-merge", "/home/x/.Xresources"]
    assert "-load" not in merge_command("/home/x/.Xresources")


def test_with_no_display_the_file_is_written_and_the_merge_is_not_claimed(tmp_path):
    calls: list[str] = []
    session = make_session(tmp_path, merge=calls.append, env={"HOME": str(tmp_path / "home")})
    edit = session.plan_changes({"Xft.dpi": "144"}).edits[0]
    result = session.apply([edit])
    assert result.ok, result.reason
    assert calls == []
    assert "Xft.dpi:\t144" in session.primary.read_text(encoding="utf-8")


def test_a_database_that_does_not_hold_the_value_fails_the_verify(tmp_path):
    session = make_session(tmp_path, query=lambda: "Xft.dpi:\t96\n")
    edit = session.plan_changes({"Xft.dpi": "144"}).edits[0]
    with pytest.raises(RuntimeError):
        session._verify_loaded(edit)


def test_an_include_is_followed_and_reported(tmp_path):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    (home / "extra").write_text("Xft.rgba: bgr\n", encoding="utf-8")
    (home / ".Xresources").write_text(
        '! base\n#include "extra"\nXft.dpi: 96\n', encoding="utf-8"
    )
    session = make_session(tmp_path)
    assert [item.written for item in session.include_chain()] == ["extra"]
    assert session.value("Xft.rgba") == "bgr"


def test_an_include_that_is_not_there_is_reported(tmp_path):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    (home / ".Xresources").write_text('#include "gone"\nXft.dpi: 96\n', encoding="utf-8")
    session = make_session(tmp_path)
    assert any("is not there" in note for note in session.notes)


def test_a_define_in_the_file_is_reported_as_a_shadowing_risk(tmp_path):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    (home / ".Xresources").write_text("#define base #181818\nXft.dpi: 96\n", encoding="utf-8")
    session = make_session(tmp_path)
    assert any("#define" in note for note in session.notes)


def test_cpp_that_is_not_installed_says_the_file_was_not_preprocessed(tmp_path):
    path = tmp_path / "Xresources"
    path.write_text("Xft.dpi: 96\n", encoding="utf-8")
    ok, detail = cpp_check(path)
    if shutil.which("cpp"):
        assert ok
    else:
        assert ok
        assert "not installed" in detail


def test_cpp_refusing_a_file_is_reported_with_its_own_message(tmp_path):
    class Fake:
        returncode = 1
        stderr = "Xresources:1:10: fatal error: nope.h: No such file\n"
        stdout = ""

    path = tmp_path / "Xresources"
    path.write_text('#include "nope.h"\n', encoding="utf-8")
    ok, detail = cpp_check(path, runner=lambda *a, **k: Fake())
    assert not ok
    assert "nope.h" in detail
