"""The picom session: reading, planning, and the check picom actually performs.

The gate tests run a real picom when one is available (``I3PAW_PICOM_BIN``),
and they assert the limits as well as the catches: picom silently ignores a
value of the wrong type, so the schema is the only thing checking that.
"""

from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path

import pytest

from i3paw import parsers
from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.schema import picom as schema
from i3paw.tools.picom import PicomSession, check_picom

from conftest import FIXTURES

PICOM_BIN = os.environ.get("I3PAW_PICOM_BIN") or shutil.which("picom")


def make_session(tmp_path: Path, extra: str = "") -> PicomSession:
    folder = tmp_path / "picom"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "picom" / "picom.conf", folder / "picom.conf")
    shutil.copy(FIXTURES / "picom" / "extra-picom.conf", folder / "extra-picom.conf")
    if extra:
        with open(folder / "picom.conf", "a", encoding="utf-8") as handle:
            handle.write(extra)
    discovery = Discovery(
        tool="picom",
        primary=folder / "picom.conf",
        exists=True,
        files=[folder / "picom.conf", folder / "extra-picom.conf"],
    )
    return PicomSession(discovery, Guard(data_root=tmp_path / "data", git=True))


def test_values_are_read_the_way_picom_reads_them(tmp_path):
    session = make_session(tmp_path)
    assert session.value(schema.BY_KEY["backend"]) == "xrender"
    assert session.value(schema.BY_KEY["vsync"]) == "yes"
    assert session.value(schema.BY_KEY["shadow"]) == "yes"
    assert session.value(schema.BY_KEY["blur-method"]) == "dual_kawase"
    assert session.value(schema.BY_KEY["use-damage"]) is None


def test_a_duplicate_key_takes_the_last_value(tmp_path):
    session = make_session(tmp_path)
    assert session.value(schema.BY_KEY["shadow-radius"]) == "16"


def test_the_three_structures_are_read_not_guessed(tmp_path):
    session = make_session(tmp_path)
    assert session.wintypes()["tooltip"] == {"fade": "true", "shadow": "false", "opacity": "0.85"}
    rules = session.rules()
    assert [rule["match"] for rule in rules] == ["focused", "class_g = 'firefox'", "name = 'xterm'"]
    assert rules[0]["actions"] == {"opacity": "1"}
    animations = session.animations()
    assert animations[0]["triggers"] == ["open", "close"]
    assert animations[0]["preset"] == "slide-in"


def test_a_condition_list_is_read_as_conditions(tmp_path):
    session = make_session(tmp_path, 'shadow-exclude = (\n\t"class_g = \'Conky\'",\n\t"!name"\n);\n')
    assert session.list_items("shadow-exclude") == ["class_g = 'Conky'", "!name"]


def test_one_setting_change_touches_one_line(tmp_path):
    session = make_session(tmp_path)
    edit = session.plan_options({"shadow-opacity": "0.6"})
    assert edit is not None
    before = edit.before.splitlines()
    after = edit.after.splitlines()
    assert len(before) == len(after)
    changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
    assert len(changed) == 1
    assert after[changed[0]] == "shadow-opacity = 0.6;"


def test_a_new_key_is_appended_and_quoted_the_way_libconfig_wants_it(tmp_path):
    session = make_session(tmp_path)
    edit = session.plan_options({"log-file": "/tmp/picom.log", "log-level": "info"})
    assert edit is not None
    assert 'log-file = "/tmp/picom.log";' in edit.after
    assert 'log-level = "info";' in edit.after


def test_an_out_of_range_value_is_refused_before_anything_is_written(tmp_path):
    session = make_session(tmp_path)
    with pytest.raises(ValueError):
        session.plan_options({"shadow-opacity": "1.5"})
    with pytest.raises(ValueError):
        session.plan_options({"corner-radius": "-4"})
    with pytest.raises(KeyError):
        session.plan_options({"frobnicate": "1"})


def test_the_wintypes_grid_keeps_the_types_it_was_not_asked_about(tmp_path):
    session = make_session(tmp_path)
    edit = session.plan_wintypes({("normal", "opacity"): "0.9"})
    assert edit is not None
    assert "normal = { opacity = 0.9; };" in edit.after
    assert "tooltip = { fade = true; shadow = false; opacity = 0.85; };" in edit.after
    assert "notification = { shadow = false; };" in edit.after


def test_clearing_a_cell_removes_it_rather_than_writing_a_zero(tmp_path):
    session = make_session(tmp_path)
    edit = session.plan_wintypes({("notification", "shadow"): None})
    assert edit is not None
    assert "notification" not in edit.after


def test_a_rule_keeps_the_keys_this_page_does_not_model(tmp_path):
    session = make_session(tmp_path)
    session.docs[session.primary] = parsers.picom.parse(
        'backend = "xrender";\nrules = (\n\t{ match = "focused"; shader = "x.glsl"; opacity = 1; },\n);\n'
    )
    session.paths = [session.primary]
    rules = session.rules()
    assert rules[-1]["extra"] == {"shader": '"x.glsl"'}
    edit = session.plan_rules(rules)
    assert edit is not None
    assert 'shader = "x.glsl";' in edit.after


def test_a_rule_with_a_bad_regex_is_refused(tmp_path):
    session = make_session(tmp_path)
    with pytest.raises(ValueError) as error:
        session.plan_rules([{"match": 'name ~= "[unclosed"', "actions": {}}])
    assert "will not compile" in str(error.value)


def test_an_animation_must_have_a_trigger_a_preset_and_a_real_direction(tmp_path):
    session = make_session(tmp_path)
    with pytest.raises(ValueError):
        session.plan_animations([{"triggers": [], "preset": "slide-in"}])
    with pytest.raises(ValueError):
        session.plan_animations([{"triggers": ["open"], "preset": "spin"}])
    with pytest.raises(ValueError):
        session.plan_animations(
            [{"triggers": ["open"], "preset": "slide-in", "direction": "sideways"}]
        )
    edit = session.plan_animations(
        [{"triggers": ["open", "close"], "preset": "slide-in", "direction": "down", "duration": "0.2"}]
    )
    assert edit is not None
    assert 'triggers = [ "open", "close" ];' in edit.after
    assert 'direction = "down";' in edit.after


def test_everything_staged_becomes_one_edit_of_one_file(tmp_path):
    session = make_session(tmp_path)
    edits = session.plan_mixed(
        options={"shadow-opacity": "0.5"},
        wintypes={("dock", "shadow"): "no"},
        rules=[{"match": "class_g = 'Firefox'", "actions": {"opacity": "0.95"}}],
    )
    assert len(edits) == 1
    after = edits[0].after
    assert "shadow-opacity = 0.5;" in after
    assert "dock = { shadow = false; clip-shadow-above = true; };" in after
    assert "class_g = 'Firefox'" in after


def test_the_candidate_always_parses_back(tmp_path):
    session = make_session(tmp_path)
    edits = session.plan_mixed(
        options={"shadow-opacity": "0.5", "log-level": "debug"},
        lists={"shadow-exclude": ["class_g = 'Conky'"]},
        animations=[{"triggers": ["open"], "preset": "appear", "scale": "0.9", "duration": "0.15"}],
    )
    text = edits[0].after
    assert parsers.picom.parse(text).render() == text


def test_without_a_binary_the_verdict_says_so(tmp_path):
    session = make_session(tmp_path)
    session.picom_bin = None
    edit = session.plan_options({"shadow-opacity": "0.5"})
    verdict = session.validate_edit(edit)
    assert verdict.ok
    assert verdict.checked_by == "schema"
    assert "never run" in verdict.message


def test_a_deprecated_key_is_reported_as_a_warning(tmp_path):
    session = make_session(tmp_path, "glx-no-stencil = true;\n")
    session.picom_bin = None
    edit = session.plan_options({"shadow-opacity": "0.5"})
    verdict = session.validate_edit(edit)
    assert verdict.ok
    assert any("glx-no-stencil" in warning for warning in verdict.warnings)


def test_apply_writes_backs_up_and_records(tmp_path):
    session = make_session(tmp_path)
    session.picom_bin = None
    edit = session.plan_options({"shadow-opacity": "0.5"})
    result = session.apply([edit])
    assert result.ok
    assert "shadow-opacity = 0.5;" in session.primary.read_text()
    assert (session.primary.parent / "picom.conf.bak").is_file()
    assert session.guard.history(session.primary)


def test_apply_refuses_and_leaves_the_file_alone_when_picom_says_no(tmp_path):
    session = make_session(tmp_path)
    stub = tmp_path / "picom-stub"
    stub.write_text(
        "#!/bin/sh\n"
        "echo 'FATAL ERROR ] Failed to parse rule at line 1.' >&2\n"
        "exit 1\n"
    )
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    session.picom_bin = str(stub)
    before = session.primary.read_text()
    edit = session.plan_options({"shadow-opacity": "0.5"})
    result = session.apply([edit])
    assert not result.ok
    assert session.primary.read_text() == before
    assert "Failed to parse rule" in result.reason


# -- the check picom itself performs --------------------------------------


def test_a_running_compositor_does_not_reject_a_config_picom_likes(tmp_path, monkeypatch):
    """picom refuses to start next to a running one; that is not the config's fault.

    On a machine that runs picom, the probe always meets the user's own
    compositor, so treating that refusal as a rejection greys out Apply for every
    picom edit on exactly the machines that use picom.
    """
    fake = tmp_path / "picom"
    fake.write_text(
        '#!/bin/sh\n'
        'echo "[ 12/08/26 16:28:41.573 session_init FATAL ERROR ] '
        'Another composite manager is already running" >&2\n'
        "exit 1\n"
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", "/nonexistent")
    monkeypatch.setenv("DISPLAY", ":0")
    ok, checked_by, message = check_picom('backend = "xrender";\n', str(fake), timeout=5)
    assert ok, message
    assert checked_by == "picom"
    assert "another compositor owns it" in message


def test_the_probe_runs_on_a_private_x_server_even_with_a_display(tmp_path, monkeypatch):
    """A second compositor on the user's screen is visible; the file is what is checked."""
    log = tmp_path / "args.txt"
    fake = tmp_path / "xvfb-run"
    fake.write_text(f'#!/bin/sh\nprintf "%s " "$@" > {log}\nexit 0\n')
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:" + os.environ.get("PATH", ""))
    monkeypatch.setenv("DISPLAY", ":0")
    ok, checked_by, _message = check_picom('backend = "xrender";\n', "/usr/bin/true", timeout=5)
    assert ok
    assert checked_by == "picom on a private X server"
    assert "--config" in log.read_text()


@pytest.mark.skipif(not PICOM_BIN, reason="set I3PAW_PICOM_BIN to run picom itself")
def test_picom_accepts_a_config_it_likes():
    text = 'backend = "xrender";\nshadow = true;\nrules = (\n\t{ match = "focused"; opacity = 0.9; },\n);\n'
    ok, _checked_by, message = check_picom(text, PICOM_BIN, timeout=3)
    assert ok, message
    assert "kept running" in message


@pytest.mark.skipif(not PICOM_BIN, reason="set I3PAW_PICOM_BIN to run picom itself")
def test_picom_rejects_a_condition_it_cannot_parse():
    text = 'backend = "xrender";\nrules = (\n\t{ match = "name ~= \\"[unclosed"; },\n);\n'
    ok, _checked_by, message = check_picom(text, PICOM_BIN, timeout=3)
    assert not ok
    assert "Premature end of pattern string" in message


@pytest.mark.skipif(not PICOM_BIN, reason="set I3PAW_PICOM_BIN to run picom itself")
def test_picom_rejects_a_config_with_no_backend():
    ok, _checked_by, message = check_picom("shadow = true;\n", PICOM_BIN, timeout=3)
    assert not ok
    assert "Backend not specified" in message


@pytest.mark.skipif(not PICOM_BIN, reason="set I3PAW_PICOM_BIN to run picom itself")
def test_picom_does_not_catch_a_value_of_the_wrong_type_which_is_why_the_schema_does():
    ok, _checked_by, _message = check_picom(
        'backend = "xrender";\nshadow = "yes";\nfrobnicate = 1;\n', PICOM_BIN, timeout=3
    )
    assert ok, "picom 13 ignores a wrongly typed value, so the schema must not"
