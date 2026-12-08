"""The alacritty session: imports, the deciding file, the gate, and the rollback.

alacritty is not installed in this environment, so the gate is exercised two
ways: against a fake binary that answers the way alacritty does (its own
"Unable to load config" line on stderr, exit 0), and with an injected probe for
the apply path. The claim that the exit code is useless is a fact about
alacritty's source, quoted in the module docstring, not something these tests can
prove without the binary.
"""

from __future__ import annotations

import shutil
import stat
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.config.fonts import FontStatus
from i3paw.schema import alacritty as schema
from i3paw.tools.alacritty import Probe, AlacrittySession, encode, probe_config, resolve_import

from conftest import fixture_text

HERE = Path(__file__).parent / "fixtures"


def make_home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    folder = home / ".config" / "alacritty"
    folder.mkdir(parents=True)
    shutil.copy(HERE / "alacritty" / "alacritty.toml", folder / "alacritty.toml")
    shutil.copy(HERE / "alacritty" / "gruvbox.toml", folder / "gruvbox.toml")
    return home


def make_session(tmp_path: Path, *, probe=None, fonts=None) -> AlacrittySession:
    home = make_home(tmp_path)
    primary = home / ".config" / "alacritty" / "alacritty.toml"
    discovery = Discovery("alacritty", primary, True, [primary], [primary])
    guard = Guard(data_root=tmp_path / "data", git=True)
    return AlacrittySession(
        discovery,
        guard,
        probe=probe or (lambda path: Probe(False, None, "alacritty is not installed")),
        fonts=fonts or (lambda family: FontStatus(family, True)),
        home=home,
        env={"HOME": str(home)},
    )


def test_the_import_chain_is_read_and_resolved(tmp_path):
    session = make_session(tmp_path)
    assert [path.name for path in session.files()] == ["alacritty.toml", "gruvbox.toml"]
    chain = session.import_chain()
    assert [(item.written, item.exists, item.loaded) for item in chain] == [
        ("gruvbox.toml", True, True)
    ]


def test_a_missing_import_is_reported_and_skipped(tmp_path):
    session = make_session(tmp_path)
    (session.primary.parent / "gruvbox.toml").unlink()
    session.load()
    assert any("is not there" in note for note in session.notes)
    assert session.import_chain()[0].exists is False


def test_the_importing_file_wins_over_the_import(tmp_path):
    session = make_session(tmp_path)
    setting = schema.BY_KEY["colors.normal.red"]
    assert session.value(setting) == "#cc241d"
    assert session.source(setting).name == "alacritty.toml"


def test_a_value_that_only_the_import_sets_comes_from_the_import(tmp_path):
    session = make_session(tmp_path)
    setting = schema.BY_KEY["colors.bright.red"]
    assert session.value(setting) == "#fb4934"
    assert session.source(setting).name == "gruvbox.toml"


def test_a_later_import_wins_over_an_earlier_one(tmp_path):
    home = make_home(tmp_path)
    primary = home / ".config" / "alacritty" / "alacritty.toml"
    (primary.parent / "later.toml").write_text('[colors.normal]\nred = "#111111"\n', encoding="utf-8")
    primary.write_text(
        '[general]\nimport = ["gruvbox.toml", "later.toml"]\n', encoding="utf-8"
    )
    session = AlacrittySession(
        Discovery("alacritty", primary, True, [primary], [primary]),
        Guard(data_root=tmp_path / "data"),
        home=home,
        env={"HOME": str(home)},
    )
    setting = schema.BY_KEY["colors.normal.red"]
    assert session.value(setting) == "#111111"
    assert session.source(setting).name == "later.toml"


def test_an_edit_goes_to_the_file_that_decides_the_value(tmp_path):
    session = make_session(tmp_path)
    result = session.plan_changes({"colors.bright.red": "#ff0000"})
    assert len(result.edits) == 1
    assert result.edits[0].path.name == "gruvbox.toml"
    assert 'red = "#ff0000"' in result.edits[0].after


def test_a_key_nobody_sets_is_written_to_the_main_config(tmp_path):
    session = make_session(tmp_path)
    result = session.plan_changes({"colors.dim.red": "#712b2b"})
    assert result.edits[0].path.name == "alacritty.toml"
    assert "[colors.dim]" in result.edits[0].after


def test_an_inline_table_key_is_edited_as_a_member(tmp_path):
    session = make_session(tmp_path)
    edit = session.plan_changes({"window.padding.x": "16"}).edits[0]
    assert "padding = { x = 16, y = 12 }" in edit.after


def test_a_cursor_key_is_edited_in_the_section_the_file_uses(tmp_path):
    session = make_session(tmp_path)
    edit = session.plan_changes({"cursor.style.shape": "Beam"}).edits[0]
    assert 'shape = "Beam"' in edit.after
    assert "[cursor.style]" in edit.after


def test_a_font_that_is_not_installed_is_skipped_with_its_reason(tmp_path):
    session = make_session(
        tmp_path,
        fonts=lambda family: FontStatus(family, False, resolved="DejaVu Sans", reason="fc-match resolved it to DejaVu Sans"),
    )
    result = session.plan_changes({"font.normal.family": "Inter"})
    assert result.edits == []
    assert result.skipped and "fc-match resolved it to DejaVu Sans" in result.skipped[0][1]


def test_an_installed_font_is_written(tmp_path):
    session = make_session(tmp_path, fonts=lambda family: FontStatus(family, True))
    edit = session.plan_changes({"font.normal.family": "DejaVu Sans Mono"}).edits[0]
    assert 'family = "DejaVu Sans Mono"' in edit.after


def test_a_bad_colour_is_refused_before_anything_is_planned(tmp_path):
    session = make_session(tmp_path)
    with pytest.raises(ValueError):
        session.plan_changes({"colors.normal.red": "red"})


def test_an_unknown_key_is_refused(tmp_path):
    session = make_session(tmp_path)
    with pytest.raises(KeyError):
        session.plan_changes({"colors.normal.chartreuse": "#123456"})


def test_the_validation_says_what_it_checked_and_what_it_did_not(tmp_path):
    session = make_session(tmp_path)
    edit = session.plan_changes({"colors.normal.red": "#ff0000"}).edits[0]
    verdict = session.validate_edit(edit)
    assert verdict.ok
    assert "alacritty itself" in verdict.checked_by
    assert "put back" in verdict.message


def test_a_candidate_with_a_bad_value_fails_the_schema_check(tmp_path):
    session = make_session(tmp_path)
    edit = session.plan_changes({"colors.normal.red": "#ff0000"}).edits[0]
    edit.after = edit.after.replace('red = "#ff0000"', 'red = "not a colour"')
    assert not session.validate_edit(edit).ok


def test_apply_writes_the_file_keeps_a_bak_and_records_a_commit(tmp_path):
    session = make_session(tmp_path)
    before = session.text()
    edit = session.plan_changes({"colors.normal.red": "#ff0000"}).edits[0]
    result = session.apply([edit])
    assert result.ok, result.reason
    assert 'red = "#ff0000"' in session.primary.read_text(encoding="utf-8")
    assert Path(str(session.primary) + ".bak").read_text(encoding="utf-8") == before
    assert session.guard.history(session.primary)


def test_a_config_alacritty_refuses_is_put_back(tmp_path):
    session = make_session(
        tmp_path,
        probe=lambda path: Probe(True, False, 'Unable to load config: invalid value'),
    )
    before = session.primary.read_text(encoding="utf-8")
    edit = session.plan_changes({"colors.normal.red": "#ff0000"}).edits[0]
    result = session.apply([edit])
    assert not result.ok
    assert "Unable to load config" in result.reason
    assert session.primary.read_text(encoding="utf-8") == before


def test_a_probe_that_could_not_run_does_not_block_the_write(tmp_path):
    session = make_session(tmp_path)
    edit = session.plan_changes({"colors.normal.red": "#ff0000"}).edits[0]
    assert session.apply([edit]).ok
    assert any("alacritty was not run" in note for note in session.probe_notes)


def test_the_probe_reads_alacritty_s_own_error_line(tmp_path):
    script = tmp_path / "alacritty"
    script.write_text(
        '#!/bin/sh\necho "Unable to load config: bad value" >&2\nexit 0\n', encoding="utf-8"
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    probe = probe_config(session_primary(tmp_path), binary=str(script), env={"DISPLAY": ":0"})
    assert probe.ran and probe.ok is False
    assert "Unable to load config" in probe.detail


def test_the_probe_treats_a_clean_run_as_clean(tmp_path):
    script = tmp_path / "alacritty"
    script.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    probe = probe_config(session_primary(tmp_path), binary=str(script), env={"DISPLAY": ":0"})
    assert probe.ran and probe.ok is True


def test_a_missing_alacritty_is_not_reported_as_a_pass(tmp_path):
    probe = probe_config(session_primary(tmp_path), binary="", env={"DISPLAY": ":0"})
    assert not probe.ran
    assert probe.ok is None
    assert "not installed" in probe.detail


def test_without_a_display_and_without_xvfb_the_probe_says_so(tmp_path):
    script = tmp_path / "alacritty"
    script.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    probe = probe_config(
        session_primary(tmp_path), binary=str(script), env={}, xvfb=""
    )
    assert not probe.ran
    assert "no display" in probe.detail


def test_the_import_of_a_file_that_is_not_there_can_be_added(tmp_path):
    session = make_session(tmp_path)
    edit = session.plan_import("extra.toml")
    assert 'import = ["gruvbox.toml", "extra.toml"]' in edit.after


def test_importing_a_file_twice_is_refused(tmp_path):
    session = make_session(tmp_path)
    with pytest.raises(ValueError):
        session.plan_import("gruvbox.toml")


def test_an_import_path_resolves_the_way_alacritty_resolves_it(tmp_path):
    source = Path("/home/someone/.config/alacritty/alacritty.toml")
    assert resolve_import(source, "themes/a.toml", Path("/home/someone")) == Path(
        "/home/someone/.config/alacritty/themes/a.toml"
    )
    assert resolve_import(source, "~/x.toml", Path("/home/someone")) == Path("/home/someone/x.toml")
    assert resolve_import(source, "/etc/a.toml", Path("/home/someone")) == Path("/etc/a.toml")


def test_booleans_and_numbers_are_written_the_way_toml_writes_them():
    assert encode(schema.BY_KEY["window.dynamic_padding"], "yes") == "true"
    assert encode(schema.BY_KEY["window.dynamic_padding"], "no") == "false"
    assert encode(schema.BY_KEY["window.opacity"], "0.9") == "0.9"
    assert encode(schema.BY_KEY["colors.normal.red"], "#ff0000") == '"#ff0000"'


def test_live_config_reload_is_read_from_the_file(tmp_path):
    session = make_session(tmp_path)
    assert session.live_reload() is True


def session_primary(tmp_path: Path) -> Path:
    return make_home(tmp_path) / ".config" / "alacritty" / "alacritty.toml"
