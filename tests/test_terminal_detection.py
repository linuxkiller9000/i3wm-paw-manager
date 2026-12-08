"""Which terminal is actually in use, and the evidence behind the answer.

Every check here is offline: a config file in a temporary home, a fake /proc, an
injected ``which``, an environment dictionary. Nothing reads the developer's own
machine except the one test that says so.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from i3paw.config import terminals

from conftest import fixture_text


def home_with(tmp_path: Path, *files: str) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    for relative in files:
        target = home / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if relative.endswith("alacritty.toml"):
            target.write_text(fixture_text("alacritty", "alacritty.toml"), encoding="utf-8")
            shutil.copy(
                Path(__file__).parent / "fixtures" / "alacritty" / "gruvbox.toml",
                target.parent / "gruvbox.toml",
            )
        elif relative.endswith(".Xresources"):
            target.write_text(fixture_text("xresources", "Xresources"), encoding="utf-8")
        else:
            target.write_text("", encoding="utf-8")
    return home


def test_the_i3_binding_is_the_strongest_evidence(tmp_path):
    home = home_with(tmp_path, ".config/kitty/kitty.conf")
    detection = terminals.detect(
        env={"HOME": str(home)}, home=str(home), i3_text=fixture_text("i3"), which=lambda b: None
    )
    assert detection.chosen is not None
    assert detection.chosen.id == "alacritty"
    kinds = {item.kind for item in detection.evidence_for("alacritty")}
    assert "i3 binding" in kinds
    assert not detection.ambiguous


def test_the_binding_is_read_through_i3_s_own_variables():
    launches = terminals.i3_launches("set $term alacritty\nbindsym $mod+Return exec $term\n")
    assert launches == [("alacritty", "bindsym $mod+Return exec $term")]


def test_a_binding_for_a_different_terminal_is_found_too():
    launches = terminals.i3_launches("bindsym $mod+Return exec kitty --single-instance\n")
    assert [found for found, _line in launches] == ["kitty"]


def test_an_existing_config_file_beats_being_installed(tmp_path):
    home = home_with(tmp_path, ".config/alacritty/alacritty.toml")
    detection = terminals.detect(
        env={"HOME": str(home)},
        home=str(home),
        i3_text="",
        which=lambda binary: "/usr/bin/kitty" if binary == "kitty" else None,
    )
    assert detection.chosen is not None
    assert detection.chosen.id == "alacritty"
    assert any(item.kind == "config file" for item in detection.evidence_for("alacritty"))


def test_an_installed_binary_alone_is_weak_evidence(tmp_path):
    home = home_with(tmp_path)
    detection = terminals.detect(
        env={"HOME": str(home)},
        home=str(home),
        i3_text="",
        which=lambda binary: "/usr/bin/kitty" if binary == "kitty" else None,
    )
    assert detection.chosen is not None
    assert detection.chosen.id == "kitty"
    assert [item.kind for item in detection.evidence_for("kitty")] == ["installed"]


def test_a_running_process_is_seen(tmp_path):
    home = home_with(tmp_path)
    proc = tmp_path / "proc"
    (proc / "4242").mkdir(parents=True)
    (proc / "4242" / "comm").write_text("xterm\n", encoding="utf-8")
    detection = terminals.detect(
        env={"HOME": str(home)}, home=str(home), i3_text="", proc_root=proc, which=lambda b: None
    )
    assert detection.chosen is not None and detection.chosen.id == "xterm"
    assert detection.candidate("xterm").running


def test_the_environment_of_the_process_is_evidence(tmp_path):
    home = home_with(tmp_path)
    detection = terminals.detect(
        env={"HOME": str(home), "TERM": "xterm-256color"},
        home=str(home),
        i3_text="",
        which=lambda b: None,
    )
    assert detection.chosen is not None and detection.chosen.id == "xterm"
    assert any(item.kind == "environment" for item in detection.evidence_for("xterm"))


def test_a_choice_made_by_hand_wins_over_everything(tmp_path):
    home = home_with(tmp_path, ".config/alacritty/alacritty.toml")
    terminals.remember("urxvt", env={"HOME": str(home), "XDG_DATA_HOME": str(home / ".local/share")}, home=str(home))
    detection = terminals.detect(
        env={"HOME": str(home), "XDG_DATA_HOME": str(home / ".local/share")},
        home=str(home),
        i3_text=fixture_text("i3"),
        which=lambda b: None,
    )
    assert detection.remembered
    assert detection.chosen is not None and detection.chosen.id == "urxvt"
    assert any(item.kind == "chosen by hand" for item in detection.evidence_for("urxvt"))


def test_the_choice_is_written_to_the_app_s_own_file(tmp_path):
    home = home_with(tmp_path)
    path = terminals.remember("kitty", env={"HOME": str(home), "XDG_DATA_HOME": str(home / ".local/share")}, home=str(home))
    assert path.name == "terminal.json"
    assert "kitty" in path.read_text(encoding="utf-8")
    assert terminals.recall(env={"HOME": str(home), "XDG_DATA_HOME": str(home / ".local/share")}, home=str(home)) == "kitty"


def test_an_unknown_choice_is_refused_and_not_written(tmp_path):
    home = home_with(tmp_path)
    try:
        terminals.remember("not-a-terminal", env={"HOME": str(home)}, home=str(home))
    except ValueError as error:
        assert "not a terminal this app knows" in str(error)
    else:  # pragma: no cover - the write must be refused
        raise AssertionError("an unknown terminal was accepted")


def test_foot_is_recognised_and_never_chosen_on_i3(tmp_path):
    home = home_with(tmp_path, ".config/foot/foot.ini")
    detection = terminals.detect(
        env={"HOME": str(home)},
        home=str(home),
        i3_text="",
        which=lambda binary: "/usr/bin/foot" if binary == "foot" else None,
    )
    assert detection.chosen is None
    assert any("Wayland-only" in note for note in detection.notes)
    assert all(candidate.terminal.x11 for candidate in detection.ranked)


def test_st_is_named_as_the_terminal_and_its_limit_is_said(tmp_path):
    """st really can be the terminal he runs; what it cannot be is themed."""
    home = home_with(tmp_path)
    detection = terminals.detect(
        env={"HOME": str(home)},
        home=str(home),
        i3_text="bindsym $mod+Return exec st\n",
        which=lambda b: None,
    )
    assert detection.chosen is not None and detection.chosen.id == "st"
    assert not detection.chosen.writable
    assert any("recompile" in note for note in detection.notes)


def test_two_equally_plausible_terminals_are_reported_as_ambiguous(tmp_path):
    home = home_with(tmp_path, ".config/kitty/kitty.conf", ".config/ghostty/config")
    detection = terminals.detect(
        env={"HOME": str(home)}, home=str(home), i3_text="", which=lambda b: None
    )
    assert detection.ambiguous
    assert any("equally" in note for note in detection.notes)


def test_nothing_found_is_said_plainly(tmp_path):
    home = home_with(tmp_path)
    detection = terminals.detect(
        env={"HOME": str(home)}, home=str(home), i3_text="", which=lambda b: None
    )
    assert detection.chosen is None
    assert detection.ranked == []
    assert any("no terminal was found" in note for note in detection.notes)


def test_alacritty_s_config_locations_are_the_ones_its_manual_lists(tmp_path):
    home = tmp_path / "home"
    candidates = terminals.alacritty_candidates(
        env={"HOME": str(home), "XDG_CONFIG_HOME": str(home / "cfg")}, home=str(home)
    )
    assert candidates[0] == home / "cfg" / "alacritty" / "alacritty.toml"
    assert home / ".alacritty.toml" in candidates
    assert Path("/etc/alacritty/alacritty.toml") in candidates


def test_the_xresources_file_is_found_under_either_name(tmp_path):
    home = home_with(tmp_path, ".Xdefaults")
    found = terminals.find_config("xterm", env={"HOME": str(home)}, home=str(home))
    assert found.exists
    assert found.primary is not None and found.primary.name == ".Xdefaults"


def test_a_terminal_with_no_config_is_not_pretended_to_have_one(tmp_path):
    home = home_with(tmp_path)
    found = terminals.find_config("kitty", env={"HOME": str(home)}, home=str(home))
    assert not found.exists
    assert found.primary is None
    assert "no config file found" in found.notes
