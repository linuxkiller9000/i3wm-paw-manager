"""The four adapters: how a look's keys become edits, and what each one proves.

The point of these tests is not that a value can be written; the sessions
already have tests for that. It is the three things an adapter adds: which of a
tool's places a preset key lands in, that a key the tool does not read is refused
by name instead of being dropped, and that the check afterwards claims no more
than the tool can prove.

Nothing here touches a real config: every test copies a fixture into tmp_path and
tests/conftest.py fails the run if a real file moves.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.presets.adapters import dunst as dunst_adapter
from i3paw.presets.adapters import i3 as i3_adapter
from i3paw.presets.adapters import picom as picom_adapter
from i3paw.presets.adapters import polybar as polybar_adapter
from i3paw.presets.adapters.base import FileAdapter
from i3paw.presets.adapter import Change, Font, Plan, PresetError, Row
from i3paw.tools.dunst import DunstSession
from i3paw.tools.i3 import I3Session
from i3paw.tools import picom as picom_tool
from i3paw.tools.picom import PicomSession
from i3paw.tools.polybar import PolybarSession

from conftest import FIXTURES

GUARD = dict(git=True)


def make_i3(tmp_path: Path, running: bool = True) -> I3Session:
    folder = tmp_path / "i3"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "i3" / "config", folder / "config")
    shutil.copy(FIXTURES / "i3" / "extra.conf", folder / "extra.conf")
    discovery = Discovery(
        tool="i3", primary=folder / "config", exists=True,
        files=[folder / "config", folder / "extra.conf"],
    )
    return I3Session(discovery, Guard(data_root=tmp_path / "data", **GUARD))


def make_picom(tmp_path: Path) -> PicomSession:
    folder = tmp_path / "picom"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "picom" / "picom.conf", folder / "picom.conf")
    discovery = Discovery(
        tool="picom", primary=folder / "picom.conf", exists=True,
        files=[folder / "picom.conf"],
    )
    return PicomSession(discovery, Guard(data_root=tmp_path / "data", **GUARD))


def make_polybar(tmp_path: Path, running: bool = True) -> PolybarSession:
    folder = tmp_path / "polybar"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "polybar" / "config.ini", folder / "config.ini")
    discovery = Discovery(
        tool="polybar", primary=folder / "config.ini", exists=True,
        files=[folder / "config.ini"],
    )
    return PolybarSession(
        discovery, Guard(data_root=tmp_path / "data", **GUARD),
        restart=lambda: None, running=lambda: running,
    )


def make_dunst(tmp_path: Path, running: bool = True) -> DunstSession:
    folder = tmp_path / "dunst"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "dunst" / "dunstrc", folder / "dunstrc")
    drop = folder / "dunstrc.d"
    drop.mkdir(exist_ok=True)
    for name in ("10-font", "50-timeout"):
        shutil.copy(FIXTURES / "dunst" / "dunstrc.d" / name, drop / name)
    discovery = Discovery(
        tool="dunst", primary=folder / "dunstrc", exists=True,
        files=[folder / "dunstrc", drop / "10-font", drop / "50-timeout"],
    )
    return DunstSession(
        discovery, Guard(data_root=tmp_path / "data", **GUARD),
        reload=lambda: None, running=lambda: running,
    )


# -- i3 -------------------------------------------------------------------


def test_i3_plans_a_directive_a_colour_and_a_bar_key_in_one_edit(tmp_path):
    adapter = i3_adapter.I3Adapter(make_i3(tmp_path))
    plan = adapter.plan([
        Change("i3", "gaps:inner", "8"),
        Change("i3", "client.focused", "#111111 #222222 #ffffff #333333 #444444"),
        Change("i3", "bar.height", "30"),
    ])
    assert len(plan.edits) == 1, "three keys in one file are one write"
    after = plan.edits[0].after
    assert "gaps inner 8" in after
    assert "#111111 #222222 #ffffff #333333 #444444" in after
    assert "height 30" in after
    rows = {row.key: row for row in plan.rows}
    # the fixture sets inner gaps twice; i3 reads the later line, so that is the
    # current value and the line the change lands on
    assert rows["gaps:inner"].current == "12"
    assert rows["bar.height"].note == "inside the bar block"
    assert "border background text indicator child_border" in rows["client.focused"].note


def test_i3_refuses_a_key_it_does_not_read_and_names_it(tmp_path):
    adapter = i3_adapter.I3Adapter(make_i3(tmp_path))
    with pytest.raises(PresetError) as refused:
        adapter.plan([Change("i3", "gaps:diagonal", "4")])
    assert "i3 does not read gaps:diagonal" in str(refused.value)


def test_i3_refuses_a_section_and_says_how_a_bar_key_is_spelled(tmp_path):
    adapter = i3_adapter.I3Adapter(make_i3(tmp_path))
    with pytest.raises(PresetError) as refused:
        adapter.plan([Change("i3", "height", "30", section="bar")])
    assert "bar.<key>" in str(refused.value)


def test_i3_refuses_a_value_its_own_schema_rejects(tmp_path):
    adapter = i3_adapter.I3Adapter(make_i3(tmp_path))
    with pytest.raises(PresetError) as refused:
        adapter.plan([Change("i3", "gaps:inner", "wide")])
    assert "gaps:inner" in str(refused.value)


def test_i3_font_keeps_the_family_when_the_look_names_one_that_is_not_installed(tmp_path):
    adapter = i3_adapter.I3Adapter(make_i3(tmp_path))
    change = adapter.font_change(Font("i3.title", size=12, family=None))
    assert change is not None
    # the fixture's font is "pango:JetBrainsMono Nerd Font 10"
    assert change.value == "pango:JetBrainsMono Nerd Font 12"


def test_i3_font_replaces_the_family_and_keeps_the_pango_prefix(tmp_path):
    adapter = i3_adapter.I3Adapter(make_i3(tmp_path))
    change = adapter.font_change(Font("i3.title", size=11, family="Iosevka", weight="bold"))
    assert change is not None
    assert change.value == "pango:Iosevka bold 11"


def test_i3_font_of_the_bar_is_a_different_slot(tmp_path):
    adapter = i3_adapter.I3Adapter(make_i3(tmp_path))
    assert adapter.font_change(Font("i3.bar", size=10)) is not None
    with pytest.raises(PresetError):
        adapter.font_change(Font("i3.rofi", size=10))


def test_i3_verify_reads_the_value_back_and_refuses_a_mismatch(tmp_path):
    adapter = i3_adapter.I3Adapter(make_i3(tmp_path))
    plan = adapter.plan([Change("i3", "gaps:inner", "8")])
    written = adapter.write(plan)
    try:
        adapter.verify(plan)
        lying = Plan(adapter="i3", rows=[Row("i3", "gaps:inner", "8", "99", section="gaps:inner")])
        with pytest.raises(PresetError) as refused:
            adapter.verify(lying)
        assert "reads" in str(refused.value)
    finally:
        adapter.restore(written)
    assert "gaps inner 12" in adapter.session.primary.read_text()


# -- picom ----------------------------------------------------------------


def test_picom_plans_its_options_and_reads_them_back(tmp_path):
    adapter = picom_adapter.PicomAdapter(make_picom(tmp_path))
    plan = adapter.plan([
        Change("picom", "shadow-radius", "14"),
        Change("picom", "corner-radius", "10"),
    ])
    assert len(plan.edits) == 1
    assert "shadow-radius = 14" in plan.edits[0].after
    assert all(row.section is None for row in plan.rows)
    written = adapter.write(plan)
    try:
        adapter.verify(plan)
    finally:
        adapter.restore(written)


def test_picom_changes_the_statement_that_decides_a_duplicated_key(tmp_path):
    # the fixture sets shadow-radius twice (12 then 16) and picom uses the last
    adapter = picom_adapter.PicomAdapter(make_picom(tmp_path))
    plan = adapter.plan([Change("picom", "shadow-radius", "14")])
    assert plan.rows[0].current == "16"
    written = adapter.write(plan)
    try:
        adapter.verify(plan)
    finally:
        adapter.restore(written)


def test_picom_refuses_a_section_and_an_unknown_option(tmp_path):
    adapter = picom_adapter.PicomAdapter(make_picom(tmp_path))
    with pytest.raises(PresetError) as section:
        adapter.plan([Change("picom", "shadow-radius", "14", section="blur")])
    assert "[options]" in str(section.value)
    with pytest.raises(PresetError) as unknown:
        adapter.plan([Change("picom", "shadow-donut", "1")])
    assert "picom has no option called shadow-donut" in str(unknown.value)


def test_picom_leaves_the_backend_the_config_already_names(tmp_path):
    """A look names no backend, and a preset never overwrites what it does not name."""
    adapter = picom_adapter.PicomAdapter(make_picom(tmp_path))
    plan = adapter.plan([Change("picom", "shadow-radius", "14")])
    assert [row.key for row in plan.rows] == ["shadow-radius"]


def test_picom_adds_the_best_backend_this_build_advertises_when_the_config_names_none(tmp_path):
    session = make_picom(tmp_path)
    config = session.primary
    kept = [
        line
        for line in config.read_text(encoding="utf-8").splitlines(True)
        if not line.startswith("backend")
    ]
    config.write_text("".join(kept), encoding="utf-8")
    session.load()
    adapter = picom_adapter.PicomAdapter(session)
    plan = adapter.plan([Change("picom", "shadow-radius", "14")])
    assert [row.key for row in plan.rows] == ["shadow-radius", "backend"]
    chosen = plan.rows[-1]
    assert chosen.current is None
    assert chosen.new == picom_tool.preferred_backend(session.picom_bin)
    advertised = picom_tool.advertised_backends(session.picom_bin)
    assert not advertised or chosen.new in advertised


def test_the_backend_chosen_is_always_one_this_build_lists(tmp_path):
    """A value the installed picom does not advertise is one it refuses at startup."""
    session = make_picom(tmp_path)
    advertised = picom_tool.advertised_backends(session.picom_bin)
    if not advertised:
        pytest.skip("no picom on this machine to ask")
    chosen = picom_tool.preferred_backend(session.picom_bin)
    assert chosen in advertised
    assert chosen == ("glx" if "glx" in advertised else advertised[0])


# -- polybar --------------------------------------------------------------


def test_polybar_writes_bar_keys_and_module_options_in_one_edit(tmp_path):
    adapter = polybar_adapter.PolybarAdapter(make_polybar(tmp_path))
    plan = adapter.plan([
        Change("polybar", "background", "#101010", section="bar/main"),
        Change("polybar", "interval", "3", section="module/cpu"),
    ])
    assert len(plan.edits) == 1, "the bar and its module are one file, so one write"
    after = plan.edits[0].after
    assert "#101010" in after
    rows = {row.section: row for row in plan.rows}
    assert rows["bar/main"].current == "#1e1e2e"
    assert rows["module/cpu"].current == "2", "the fixture sets interval twice; the later wins"


def test_polybar_changes_the_line_that_decides_a_duplicated_key(tmp_path):
    adapter = polybar_adapter.PolybarAdapter(make_polybar(tmp_path))
    plan = adapter.plan([Change("polybar", "interval", "3", section="module/cpu")])
    written = adapter.write(plan)
    try:
        adapter.verify(plan)
    finally:
        adapter.restore(written)


def test_polybar_refuses_an_unknown_module_and_an_unknown_section(tmp_path):
    adapter = polybar_adapter.PolybarAdapter(make_polybar(tmp_path))
    with pytest.raises(PresetError) as module:
        adapter.plan([Change("polybar", "interval", "3", section="module/weather")])
    assert "no [module/weather]" in str(module.value)
    with pytest.raises(PresetError) as section:
        adapter.plan([Change("polybar", "interval", "3", section="modules")])
    assert "[bar/<name>]" in str(section.value)


def test_polybar_font_keeps_its_descriptors_and_offset(tmp_path):
    adapter = polybar_adapter.PolybarAdapter(make_polybar(tmp_path))
    change = adapter.font_change(Font("polybar.bar", size=12, family=None))
    assert change is not None
    # the fixture's font-0 is "JetBrainsMono Nerd Font:size=10;2"
    assert change.value == "JetBrainsMono Nerd Font:size=12;2"
    assert change.section == "bar/main"


def test_polybar_font_can_change_the_family_and_weight(tmp_path):
    adapter = polybar_adapter.PolybarAdapter(make_polybar(tmp_path))
    change = adapter.font_change(Font("polybar.bar", size=10, weight="bold", family="Iosevka"))
    assert change is not None
    assert change.value == "Iosevka:size=10:weight=bold;2"


# -- dunst ----------------------------------------------------------------


def test_dunst_writes_to_the_file_that_decides_the_value(tmp_path):
    adapter = dunst_adapter.DunstAdapter(make_dunst(tmp_path))
    plan = adapter.plan([
        Change("dunst", "font", "Iosevka 12", section="global"),
        Change("dunst", "corner_radius", "8", section="global"),
    ])
    files = [edit.path.name for edit in plan.edits]
    assert "10-font" in files, "the drop-in sets font, so the change goes there"
    rows = {row.key: row for row in plan.rows}
    assert rows["font"].note == "written to 10-font"
    assert rows["font"].current == "Iosevka 11"


def test_dunst_refuses_a_key_it_does_not_read_in_that_section(tmp_path):
    adapter = dunst_adapter.DunstAdapter(make_dunst(tmp_path))
    with pytest.raises(PresetError) as refused:
        adapter.plan([Change("dunst", "frame_colour", "#313244", section="global")])
    assert "frame_colour" in str(refused.value)


def test_dunst_font_keeps_the_family_when_the_look_names_one_that_is_not_installed(tmp_path):
    adapter = dunst_adapter.DunstAdapter(make_dunst(tmp_path))
    change = adapter.font_change(Font("dunst.global", size=13, family=None))
    assert change is not None
    assert change.value == "Iosevka 13"
    assert change.section == "global"


# -- the shared base ------------------------------------------------------


def test_an_adapter_with_no_session_says_so_instead_of_failing_later(tmp_path):
    adapter = picom_adapter.PicomAdapter(None)
    availability = adapter.available()
    assert availability.usable is False
    assert "no picom config" in availability.reason


def test_reload_is_skipped_when_the_tool_is_not_running_and_verify_agrees(tmp_path, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(
        "i3paw.presets.adapters.base.reloading.reload_tool", lambda tool: calls.append(tool)
    )
    adapter = dunst_adapter.DunstAdapter(make_dunst(tmp_path, running=False))
    plan = adapter.plan([Change("dunst", "corner_radius", "8", section="global")])
    written = adapter.write(plan)
    try:
        adapter.reload()
        assert calls == [], "a daemon that is not running has nothing to reload"
        adapter.verify(plan)
    finally:
        adapter.restore(written)


def test_verify_refuses_when_the_tool_died_on_the_new_config(tmp_path, monkeypatch):
    monkeypatch.setattr("i3paw.presets.adapters.base.reloading.reload_tool", lambda tool: None)
    state = {"now": True}
    session = make_dunst(tmp_path, running=True)
    session.running = lambda: state["now"]
    adapter = dunst_adapter.DunstAdapter(session)
    plan = adapter.plan([Change("dunst", "corner_radius", "8", section="global")])
    written = adapter.write(plan)
    try:
        adapter.reload()
        state["now"] = False
        with pytest.raises(PresetError) as refused:
            adapter.verify(plan)
        assert "not running" in str(refused.value)
    finally:
        adapter.restore(written)


def test_write_keeps_the_original_and_restore_puts_the_bytes_back(tmp_path):
    adapter = polybar_adapter.PolybarAdapter(make_polybar(tmp_path))
    original = adapter.session.primary.read_text()
    plan = adapter.plan([Change("polybar", "background", "#101010", section="bar/main")])
    written = adapter.write(plan)
    assert adapter.session.primary.read_text() != original
    bak = Path(str(adapter.session.primary) + ".bak")
    assert bak.read_text() == original, "the .bak is the file as it was before the preset"
    assert written.commits, "the write is recorded in the local history"
    adapter.restore(written)
    assert adapter.session.primary.read_text() == original


def test_the_notes_name_what_each_gate_cannot_catch(tmp_path):
    notes = {
        "i3": i3_adapter.I3Adapter(make_i3(tmp_path)).notes(),
        "picom": picom_adapter.PicomAdapter(make_picom(tmp_path)).notes(),
        "polybar": polybar_adapter.PolybarAdapter(make_polybar(tmp_path)).notes(),
        "dunst": dunst_adapter.DunstAdapter(make_dunst(tmp_path)).notes(),
    }
    assert all(notes.values())
    assert "no dry run" in " ".join(notes["picom"])
    assert "no config validator" in " ".join(notes["polybar"])
    assert "no config validator" in " ".join(notes["dunst"])
    assert "no query for the config" in " ".join(notes["i3"])
    assert issubclass(i3_adapter.I3Adapter, FileAdapter)
