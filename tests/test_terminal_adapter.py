"""The terminal as a preset adapter: components, plan, write, restore, notes."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from i3paw.config import terminals
from i3paw.config.backup import Guard
from i3paw.config.fonts import FontStatus
from i3paw.presets import Adapter, Change, PresetError
from i3paw.presets.terminal_adapter import TerminalAdapter, component_of
from i3paw.tools.alacritty import Probe

from conftest import fixture_text

HERE = Path(__file__).parent / "fixtures"


def make_home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    folder = home / ".config" / "alacritty"
    folder.mkdir(parents=True)
    shutil.copy(HERE / "alacritty" / "alacritty.toml", folder / "alacritty.toml")
    shutil.copy(HERE / "alacritty" / "gruvbox.toml", folder / "gruvbox.toml")
    shutil.copy(HERE / "xresources" / "Xresources", home / ".Xresources")
    return home


def make_adapter(tmp_path: Path, *, installed=("DejaVu Sans Mono",)) -> TerminalAdapter:
    home = make_home(tmp_path)
    env = {"HOME": str(home), "XDG_DATA_HOME": str(home / ".local/share")}
    detection = terminals.detect(
        env=env, home=str(home), i3_text=fixture_text("i3"), which=lambda binary: None
    )
    adapter = TerminalAdapter(
        env=env,
        home=home,
        guard=Guard(data_root=tmp_path / "data", git=True),
        detection=detection,
        fonts=lambda family: FontStatus(family, family in installed, reason="not here"),
    )
    adapter.alacritty.probe = lambda path: Probe(False, None, "alacritty is not installed")
    adapter.xresources.query = lambda: ""
    return adapter


def change(key: str, value: str) -> Change:
    return Change(tool="terminal", key=key, value=value)


def test_the_adapter_serves_the_three_components_its_keys_belong_to():
    assert TerminalAdapter.components == ("terminal", "fonts", "cursors")
    assert component_of("colors.normal.red") == "terminal"
    assert component_of("XTerm*color0") == "terminal"
    assert component_of("Xft.dpi") == "fonts"
    assert component_of("Xcursor.size") == "cursors"


def test_a_key_from_nowhere_is_refused_with_its_name():
    with pytest.raises(PresetError) as error:
        component_of("i3.gaps.inner")
    assert "i3.gaps.inner" in str(error.value)


def test_the_adapter_satisfies_the_interface(tmp_path):
    assert isinstance(make_adapter(tmp_path), Adapter)


def test_available_says_the_configs_are_there(tmp_path):
    availability = make_adapter(tmp_path).available()
    assert availability.config
    assert availability.usable


def test_a_change_is_placed_in_its_component(tmp_path):
    adapter = make_adapter(tmp_path)
    assert adapter.component_for(change("Xft.dpi", "144")) == "fonts"
    assert adapter.component_for(change("colors.normal.red", "#ff0000")) == "terminal"


def test_plan_produces_one_edit_per_file_and_writes_nothing(tmp_path):
    adapter = make_adapter(tmp_path)
    before = adapter.alacritty.text()
    plan = adapter.plan([change("colors.normal.red", "#ff0000"), change("Xft.dpi", "144")])
    assert len(plan.edits) == 2
    assert {edit.path.name for edit in plan.edits} == {"alacritty.toml", ".Xresources"}
    assert adapter.alacritty.text() == before


def test_a_font_that_is_not_installed_becomes_a_skip_with_its_sentence(tmp_path):
    adapter = make_adapter(tmp_path)
    plan = adapter.plan([change("font.normal.family", "Inter")])
    assert plan.edits == []
    assert len(plan.skipped) == 1
    assert plan.skipped[0].component == "terminal"
    assert "not installed" in str(plan.skipped[0])


def test_an_unknown_key_raises_rather_than_being_dropped(tmp_path):
    adapter = make_adapter(tmp_path)
    with pytest.raises(PresetError):
        adapter.plan([change("colors.normal.chartreuse", "#123456")])


def test_validate_accepts_a_good_plan_and_names_its_check(tmp_path):
    adapter = make_adapter(tmp_path)
    plan = adapter.plan([change("colors.normal.red", "#ff0000")])
    adapter.validate(plan)
    assert plan.validations and plan.validations[0].ok


def test_write_then_restore_puts_every_byte_back(tmp_path):
    adapter = make_adapter(tmp_path)
    original = adapter.alacritty.primary.read_text(encoding="utf-8")
    plan = adapter.plan([change("colors.normal.red", "#ff0000")])
    written = adapter.write(plan)
    assert written.files
    assert 'red = "#ff0000"' in adapter.alacritty.primary.read_text(encoding="utf-8")
    assert Path(str(adapter.alacritty.primary) + ".bak").read_text(encoding="utf-8") == original
    adapter.restore(written)
    assert adapter.alacritty.primary.read_text(encoding="utf-8") == original


def test_verify_does_not_claim_a_check_it_could_not_run(tmp_path):
    adapter = make_adapter(tmp_path)
    plan = adapter.plan([change("colors.normal.red", "#ff0000")])
    written = adapter.write(plan)
    adapter.verify(plan)
    assert any("alacritty is not installed" in note for note in adapter._notes)
    adapter.restore(written)


def test_verify_raises_when_alacritty_refuses_the_written_file(tmp_path):
    adapter = make_adapter(tmp_path)
    plan = adapter.plan([change("colors.normal.red", "#ff0000")])
    adapter.alacritty.probe = lambda path: Probe(True, False, "Unable to load config: bad")
    written = adapter.write(plan)
    with pytest.raises(PresetError) as error:
        adapter.verify(plan)
    assert "Unable to load config" in str(error.value)
    adapter.restore(written)


def test_reload_merges_xresources_and_says_nothing_when_it_cannot(tmp_path):
    adapter = make_adapter(tmp_path)
    merged: list[Path] = []
    adapter.xresources.merge = merged.append
    adapter.reload()
    assert merged == [adapter.xresources.primary]


def test_the_notes_say_what_the_gate_cannot_catch(tmp_path):
    notes = " ".join(make_adapter(tmp_path).notes())
    assert "no validator" in notes
    assert "Unused config key" in notes
    assert "opened after the merge" in notes
    assert "fc-match" in notes


def test_the_notes_mention_a_disabled_live_reload(tmp_path):
    adapter = make_adapter(tmp_path)
    adapter.alacritty.primary.write_text(
        '[general]\nlive_config_reload = false\n', encoding="utf-8"
    )
    adapter.alacritty.load()
    assert any("live_config_reload = false" in note for note in adapter.notes())


def test_with_no_config_at_all_the_adapter_says_values_have_nowhere_to_land(tmp_path):
    home = tmp_path / "empty"
    home.mkdir()
    adapter = TerminalAdapter(
        env={"HOME": str(home)}, home=home, guard=Guard(data_root=tmp_path / "data")
    )
    availability = adapter.available()
    assert not availability.config
    assert "nowhere to land" in availability.reason


def test_a_plan_for_a_key_with_no_config_raises_instead_of_pretending(tmp_path):
    home = tmp_path / "empty"
    home.mkdir()
    adapter = TerminalAdapter(env={"HOME": str(home)}, home=home, guard=None)
    with pytest.raises(PresetError) as error:
        adapter.plan([change("colors.normal.red", "#ff0000")])
    assert "no alacritty config" in str(error.value)
