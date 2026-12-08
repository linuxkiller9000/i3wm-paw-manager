"""The rofi session and its adapter: which file decides a value, and what checks it.

The cases that matter are the ones where a plausible implementation is wrong:

* a ``@theme`` line makes everything above it dead text, so a change must not be
  written there, and a value that sits there must be reported as having no effect;
* an import is resolved relative to the importing file, so the probe handed to
  ``rofi -rasi-validate`` has to sit beside the file it stands in for;
* rofi runs per invocation, so there is no reload and nothing to read back.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.presets import Adapter, Change, PresetError
from i3paw.tools.rofi import (
    RofiAdapter,
    RofiSession,
    candidates,
    discover_rofi,
    font_family,
    font_installed,
    installed_families,
    resolve_theme,
    theme_dirs,
)

from conftest import FIXTURES

FAKE_ROFI = """#!/bin/sh
# A stand-in for rofi, so the plumbing can be tested without rofi installed.
# It proves where the probe is written and how its answer is read; it proves
# nothing about how real rofi parses a theme.
case "$1" in
  -v) echo "Version: 2.1.2"; exit 0 ;;
  -rasi-validate)
    file="$2"
    if grep -q BROKEN "$file"; then
      echo "Failed to parse theme: BROKEN on line 2" >&2
      exit 1
    fi
    if grep -q '@theme' "$file"; then
      dir=$(dirname "$file")
      if [ ! -f "$dir/themes/gruvbox-dark-faded.rasi" ]; then
        echo "Failed to open theme: themes/gruvbox-dark-faded.rasi" >&2
        exit 1
      fi
    fi
    exit 0 ;;
esac
exit 0
"""


def make_home(tmp_path: Path, *, with_theme: bool = True) -> Path:
    home = tmp_path / "home"
    rofi = home / ".config" / "rofi"
    rofi.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / "rofi" / "config.rasi", rofi / "config.rasi")
    if with_theme:
        (rofi / "themes").mkdir(exist_ok=True)
        shutil.copy(
            FIXTURES / "rofi" / "themes" / "gruvbox-dark-faded.rasi",
            rofi / "themes" / "gruvbox-dark-faded.rasi",
        )
    return home


def make_fake_rofi(tmp_path: Path) -> Path:
    path = tmp_path / "bin" / "rofi"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(FAKE_ROFI, encoding="utf-8")
    path.chmod(0o755)
    return path


def session_for(home: Path, *, tmp_path: Path, binary=None, families=None) -> RofiSession:
    discovery = discover_rofi(home=str(home), env={"HOME": str(home)})
    return RofiSession(
        discovery,
        Guard(data_root=tmp_path / "data", git=True),
        binary=binary,
        families=families if families is not None else {"dejavu sans", "inter"},
        env={"HOME": str(home)},
        home=str(home),
    )


# -- finding the files ------------------------------------------------------


def test_the_config_path_is_the_one_rofi_builds(tmp_path):
    home = make_home(tmp_path)
    discovery = discover_rofi(home=str(home), env={"HOME": str(home)})
    assert discovery.primary == home / ".config" / "rofi" / "config.rasi"
    assert discovery.exists


def test_the_theme_is_found_in_the_config_s_theme_directory(tmp_path):
    home = make_home(tmp_path)
    discovery = discover_rofi(home=str(home), env={"HOME": str(home)})
    assert [path.name for path in discovery.files] == ["config.rasi", "gruvbox-dark-faded.rasi"]


def test_a_missing_theme_is_named_rather_than_ignored(tmp_path):
    home = make_home(tmp_path, with_theme=False)
    discovery = discover_rofi(home=str(home), env={"HOME": str(home)})
    assert discovery.files == [home / ".config" / "rofi" / "config.rasi"]
    assert any("gruvbox-dark-faded" in note for note in discovery.notes)


def test_no_config_at_all_is_reported_as_missing(tmp_path):
    home = tmp_path / "empty"
    home.mkdir()
    discovery = discover_rofi(home=str(home), env={"HOME": str(home)})
    assert not discovery.exists
    assert discovery.primary == candidates(home=str(home), env={"HOME": str(home)})[0]
    assert "no config.rasi" in " ".join(discovery.notes)


def test_a_theme_name_is_resolved_with_both_extensions(tmp_path):
    home = make_home(tmp_path)
    rofi = home / ".config" / "rofi"
    (rofi / "themes" / "extra.rasinc").write_text("window { }\n", encoding="utf-8")
    found = resolve_theme("extra", env={"HOME": str(home)}, home=str(home))
    assert found == rofi / "themes" / "extra.rasinc"
    assert theme_dirs(env={"HOME": str(home)}, home=str(home))[0] == rofi / "themes"


# -- which file decides a value ---------------------------------------------


def test_a_value_after_the_theme_comes_from_the_config(tmp_path):
    session = session_for(make_home(tmp_path), tmp_path=tmp_path)
    assert session.raw("window", "width") == "640px"
    assert session.owner("window", "width")[0].name == "config.rasi"


def test_a_value_only_the_theme_sets_comes_from_the_theme(tmp_path):
    session = session_for(make_home(tmp_path), tmp_path=tmp_path)
    assert session.raw("listview", "cycle") == "true"
    assert session.owner("listview", "cycle")[0].name == "gruvbox-dark-faded.rasi"


def test_the_modi_are_read_and_not_touched(tmp_path):
    session = session_for(make_home(tmp_path), tmp_path=tmp_path)
    assert session.modi() == "drun,run,window"
    assert "configuration" not in session.selectors()


def test_a_value_above_the_theme_is_reported_as_having_no_effect(tmp_path):
    home = make_home(tmp_path)
    config = home / ".config" / "rofi" / "config.rasi"
    text = config.read_text(encoding="utf-8")
    config.write_text(
        text.replace(
            '@theme "gruvbox-dark-faded"',
            'listview {\n    reverse: true;\n}\n\n@theme "gruvbox-dark-faded"',
        ),
        encoding="utf-8",
    )
    session = session_for(home, tmp_path=tmp_path)
    assert session.raw("listview", "reverse") is None  # nothing reads the dead line
    assert "resets the theme" in session.stale_reason("listview", "reverse")


def test_a_property_rofi_does_not_read_on_that_widget_is_named(tmp_path):
    home = make_home(tmp_path)
    config = home / ".config" / "rofi" / "config.rasi"
    config.write_text(
        config.read_text(encoding="utf-8").replace("    lines: 8;", "    lines: 8;\n    widht: 4px;"),
        encoding="utf-8",
    )
    session = session_for(home, tmp_path=tmp_path)
    assert ("listview", "widht") in session.unknown_properties()


# -- planning ---------------------------------------------------------------


def test_a_change_goes_to_the_file_that_decides_the_value(tmp_path):
    session = session_for(make_home(tmp_path), tmp_path=tmp_path)
    edits = session.plan_changes([("listview", "cycle", "false")])
    assert len(edits) == 1
    assert edits[0].path.name == "gruvbox-dark-faded.rasi"
    # the file writes `cycle:   false;`, and the spacing it used is kept
    assert "cycle:   false;" in edits[0].after


def test_a_change_the_config_decides_is_written_there(tmp_path):
    session = session_for(make_home(tmp_path), tmp_path=tmp_path)
    edits = session.plan_changes([("window", "width", "720px")])
    assert edits[0].path.name == "config.rasi"
    assert "width: 720px;" in edits[0].after
    assert "width: 640px;" not in edits[0].after


def test_a_new_property_is_added_below_the_theme(tmp_path):
    home = make_home(tmp_path)
    session = session_for(home, tmp_path=tmp_path)
    edits = session.plan_changes([("overlay", "padding", "6px")])
    after = edits[0].after
    assert after.index("overlay {") > after.index("@theme")


def test_a_value_of_the_wrong_shape_is_refused_before_anything_is_planned(tmp_path):
    session = session_for(make_home(tmp_path), tmp_path=tmp_path)
    with pytest.raises(ValueError):
        session.plan_changes([("window", "width", "wide")])


def test_a_property_rofi_does_not_read_is_refused_by_name(tmp_path):
    session = session_for(make_home(tmp_path), tmp_path=tmp_path)
    with pytest.raises(KeyError):
        session.plan_changes([("window", "lines", "8")])


# -- the gate ---------------------------------------------------------------


def test_without_rofi_the_check_says_it_is_the_app_s_own(tmp_path):
    session = session_for(make_home(tmp_path), tmp_path=tmp_path, binary=None)
    edit = session.plan_changes([("window", "width", "720px")])[0]
    verdict = session.validate_edit(edit)
    assert verdict.ok
    assert verdict.checked_by == "rasi parser and schema"
    assert "not installed" in verdict.message
    assert "not installed" in session.gate_note()


def test_rofi_s_own_check_is_used_when_it_is_there(tmp_path):
    fake = make_fake_rofi(tmp_path)
    session = session_for(make_home(tmp_path), tmp_path=tmp_path, binary=str(fake))
    edit = session.plan_changes([("window", "width", "720px")])[0]
    verdict = session.validate_edit(edit)
    assert verdict.ok, verdict.message
    assert verdict.checked_by == "rofi -rasi-validate"
    assert "rofi 2.1.2" in session.gate_note()


def test_rofi_s_refusal_stops_the_change_with_its_own_message(tmp_path):
    fake = make_fake_rofi(tmp_path)
    session = session_for(make_home(tmp_path), tmp_path=tmp_path, binary=str(fake))
    edit = session.plan_changes([("entry", "placeholder", '"BROKEN"')])[0]
    verdict = session.validate_edit(edit)
    assert not verdict.ok
    assert "BROKEN" in verdict.message


def test_the_probe_is_written_beside_the_file_so_imports_still_resolve(tmp_path):
    """A probe in /tmp would not find `themes/...` and would reject a good file."""
    fake = make_fake_rofi(tmp_path)
    home = make_home(tmp_path, with_theme=False)
    session = session_for(home, tmp_path=tmp_path, binary=str(fake))
    edit = session.plan_changes([("window", "width", "720px")])[0]
    verdict = session.validate_edit(edit)
    # the fake fails only because the theme the file imports is not beside it
    assert not verdict.ok
    assert "Failed to open theme" in verdict.message


def test_no_probe_file_is_left_behind(tmp_path):
    fake = make_fake_rofi(tmp_path)
    home = make_home(tmp_path)
    session = session_for(home, tmp_path=tmp_path, binary=str(fake))
    edit = session.plan_changes([("window", "width", "720px")])[0]
    session.validate_edit(edit)
    left = list((home / ".config" / "rofi").glob(".i3paw-probe-*"))
    assert left == []


def test_a_property_outside_a_section_is_refused(tmp_path):
    session = session_for(make_home(tmp_path), tmp_path=tmp_path, binary=None)
    edit = session.plan_changes([("window", "width", "720px")])[0]
    broken = edit.after + "\nwidth: 10px;\n"
    from i3paw.tools.i3 import Edit

    verdict = session.validate_edit(Edit(edit.path, edit.before, broken, "broken", edit.state))
    assert not verdict.ok
    assert "outside any section" in verdict.message


def test_a_property_rofi_ignores_is_a_warning_not_a_refusal(tmp_path):
    session = session_for(make_home(tmp_path), tmp_path=tmp_path, binary=None)
    edit = session.plan_changes([("window", "width", "720px")])[0]
    from i3paw.tools.i3 import Edit

    with_typo = edit.after.replace("    width: 720px;", "    width: 720px;\n    widht: 4px;")
    verdict = session.validate_edit(Edit(edit.path, edit.before, with_typo, "typo", edit.state))
    assert verdict.ok
    assert any("widht" in warning for warning in verdict.warnings)


# -- applying ---------------------------------------------------------------


def test_apply_writes_a_backup_and_a_commit(tmp_path):
    home = make_home(tmp_path)
    session = session_for(home, tmp_path=tmp_path, binary=None)
    config = home / ".config" / "rofi" / "config.rasi"
    before = config.read_text(encoding="utf-8")
    edit = session.plan_changes([("window", "width", "720px")])[0]
    result = session.apply([edit])
    assert result.ok, result.reason
    assert "width: 720px;" in config.read_text(encoding="utf-8")
    assert Path(str(config) + ".bak").read_text(encoding="utf-8") == before
    assert result.commit is not None


def test_a_refused_candidate_leaves_the_file_and_the_backup_alone(tmp_path):
    fake = make_fake_rofi(tmp_path)
    home = make_home(tmp_path)
    session = session_for(home, tmp_path=tmp_path, binary=str(fake))
    config = home / ".config" / "rofi" / "config.rasi"
    before = config.read_text(encoding="utf-8")
    edit = session.plan_changes([("entry", "placeholder", '"BROKEN"')])[0]
    result = session.apply([edit])
    assert not result.ok
    assert config.read_text(encoding="utf-8") == before
    assert not Path(str(config) + ".bak").exists()


# -- fonts ------------------------------------------------------------------


@pytest.mark.parametrize(
    "value,family",
    [
        ('"JetBrains Mono 11"', "JetBrains Mono"),
        ('"Inter 10"', "Inter"),
        ('"DejaVu Sans Bold 10"', "DejaVu Sans"),
        ('"Mono 10.5"', "Mono"),
        ("", None),
    ],
)
def test_a_font_value_yields_its_family(value, family):
    assert font_family(value) == family


def test_a_family_is_checked_against_what_is_installed():
    families = {"inter", "dejavu sans"}
    assert font_installed("Inter", families=families) is True
    assert font_installed("JetBrains Mono", families=families) is False
    assert font_installed(None, families=families) is None


def test_fontconfig_missing_is_not_the_same_answer_as_font_missing(monkeypatch):
    """No fc-list is "cannot tell", which is not the same as "not installed"."""
    monkeypatch.setattr("i3paw.tools.rofi.shutil.which", lambda name: None)
    assert installed_families() is None
    assert font_installed("Inter") is None


def test_the_fixture_names_two_fonts_and_neither_is_installed_here(tmp_path):
    session = session_for(make_home(tmp_path), tmp_path=tmp_path, families={"dejavu sans"})
    assert set(session.missing_fonts()) == {"Inter", "JetBrains Mono"}


# -- the adapter ------------------------------------------------------------


def adapter_for(tmp_path, *, binary=None) -> RofiAdapter:
    return RofiAdapter(session_for(make_home(tmp_path), tmp_path=tmp_path, binary=binary))


def test_the_adapter_satisfies_the_interface(tmp_path):
    assert isinstance(adapter_for(tmp_path), Adapter)


def test_the_adapter_serves_the_launcher_component(tmp_path):
    adapter = adapter_for(tmp_path)
    change = Change(tool="rofi", section="window", key="width", value="720px")
    assert adapter.components == ("rofi",)
    assert adapter.component_for(change) == "rofi"


def test_a_change_without_a_widget_is_refused_with_the_reason(tmp_path):
    adapter = adapter_for(tmp_path)
    with pytest.raises(PresetError) as caught:
        adapter.plan([Change(tool="rofi", key="width", value="720px")])
    assert "needs the widget" in str(caught.value)


def test_a_property_rofi_does_not_read_is_refused_with_the_entry_named(tmp_path):
    adapter = adapter_for(tmp_path)
    with pytest.raises(PresetError) as caught:
        adapter.plan([Change(tool="rofi", section="window", key="lines", value="8")])
    assert "[window] lines" in str(caught.value)


def test_a_font_that_is_not_installed_is_a_skip_and_the_rest_still_plans(tmp_path):
    adapter = adapter_for(tmp_path)
    plan = adapter.plan(
        [
            Change(tool="rofi", section="window", key="font", value='"JetBrains Mono 11"'),
            Change(tool="rofi", section="window", key="width", value="720px"),
        ]
    )
    assert len(plan.skipped) == 1
    assert "JetBrains Mono is not installed" in plan.skipped[0].reason
    assert plan.skipped[0].component == "fonts"
    assert len(plan.edits) == 1
    assert "width: 720px" in plan.edits[0].after
    # the font was left exactly as it was, not written with a substitute family
    assert 'font: "JetBrains Mono 11"' in plan.edits[0].after


def test_an_installed_font_is_written(tmp_path):
    adapter = adapter_for(tmp_path)
    plan = adapter.plan([Change(tool="rofi", section="window", key="font", value='"Inter 12"')])
    assert plan.skipped == []
    assert len(plan.edits) == 1
    assert 'font: "Inter 12";' in plan.edits[0].after


def test_the_adapter_says_what_its_check_cannot_catch(tmp_path):
    notes = adapter_for(tmp_path).notes()
    assert any("rasi-validate" in note for note in notes)
    assert any("cannot catch" in note for note in notes)
    assert any("nothing to reload" in note for note in notes)


def test_availability_says_whether_rofi_is_there(tmp_path):
    absent = adapter_for(tmp_path, binary=None).available()
    assert absent.installed is False
    assert "not installed" in absent.reason
    assert absent.usable is False
    assert adapter_for(tmp_path, binary=None).available().config is True


def test_the_whole_round_trip_writes_checks_and_restores(tmp_path):
    home = make_home(tmp_path)
    session = session_for(home, tmp_path=tmp_path, binary=None)
    adapter = RofiAdapter(session)
    config = home / ".config" / "rofi" / "config.rasi"
    before = config.read_text(encoding="utf-8")

    plan = adapter.plan([Change(tool="rofi", section="window", key="width", value="720px")])
    adapter.validate(plan)
    assert [verdict.ok for verdict in plan.validations] == [True]

    written = adapter.write(plan)
    assert written.files == [config]
    assert written.bak and written.bak[0].created
    assert written.commits
    assert "width: 720px;" in config.read_text(encoding="utf-8")

    adapter.reload()  # nothing to reload, and it says so in notes()
    adapter.verify(plan)

    adapter.restore(written)
    assert config.read_text(encoding="utf-8") == before


def test_verify_notices_a_file_that_is_not_what_was_written(tmp_path):
    home = make_home(tmp_path)
    session = session_for(home, tmp_path=tmp_path, binary=None)
    adapter = RofiAdapter(session)
    plan = adapter.plan([Change(tool="rofi", section="window", key="width", value="720px")])
    written = adapter.write(plan)
    config = home / ".config" / "rofi" / "config.rasi"
    config.write_text(config.read_text(encoding="utf-8") + "\n/* edited by something else */\n", encoding="utf-8")
    with pytest.raises(RuntimeError):
        adapter.verify(plan)
    adapter.restore(written)
