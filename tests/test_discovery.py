"""Discovery: find what each tool would read, including everything it pulls in.

All of it against a fake home, so these tests prove the search order without
any chance of touching a real config.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import fixture_text, write_config
from i3paw.config import paths


@pytest.fixture
def home(tmp_path: Path) -> Path:
    h = tmp_path / "home"
    h.mkdir()
    return h


def env_for(home: Path) -> dict[str, str]:
    return {"HOME": str(home)}


def test_finds_all_four_in_the_default_places(home: Path) -> None:
    for tool in paths.TOOLS:
        write_config(home, tool)
    found = paths.discover_all(env=env_for(home), home=str(home))
    assert {tool: d.exists for tool, d in found.items()} == {
        "i3": True,
        "picom": True,
        "polybar": True,
        "dunst": True,
    }
    assert found["i3"].primary == home / ".config/i3/config"


def test_missing_config_is_reported_not_invented(home: Path) -> None:
    found = paths.discover("dunst", env=env_for(home), home=str(home))
    assert found.exists is False
    assert found.missing is True
    assert found.files == []
    assert found.candidates[0] == home / ".config/dunst/dunstrc"


def test_xdg_config_home_wins(home: Path, tmp_path: Path) -> None:
    xdg = tmp_path / "xdg"
    (xdg / "i3").mkdir(parents=True)
    (xdg / "i3" / "config").write_text("font pango:mono 8\n", encoding="utf-8")
    write_config(home, "i3")  # also present under ~/.config
    env = {"HOME": str(home), "XDG_CONFIG_HOME": str(xdg)}
    found = paths.discover("i3", env=env, home=str(home))
    assert found.primary == xdg / "i3" / "config"


def test_i3_include_chain_follows_globs(home: Path) -> None:
    config = write_config(home, "i3")
    conf_d = home / ".config/i3/conf.d"
    conf_d.mkdir()
    (conf_d / "10-keys.conf").write_text("bindsym $mod+d exec dmenu_run\n", encoding="utf-8")
    (conf_d / "20-ws.conf").write_text("workspace 2 output DP-1\n", encoding="utf-8")
    config.write_text(
        "gaps inner 10\ninclude ~/.config/i3/conf.d/*.conf\n", encoding="utf-8"
    )
    found = paths.discover("i3", env=env_for(home), home=str(home))
    assert found.exists is True
    assert found.primary == config
    assert [p.name for p in found.files] == ["config", "10-keys.conf", "20-ws.conf"]


def test_i3_include_that_matches_nothing_is_noted(home: Path) -> None:
    config = write_config(home, "i3")
    config.write_text("include ~/.config/i3/nothere.conf\n", encoding="utf-8")
    found = paths.discover("i3", env=env_for(home), home=str(home))
    assert any("matched nothing" in note for note in found.notes)


def test_polybar_relative_include_file(home: Path) -> None:
    config = write_config(home, "polybar")
    (config.parent / "modules.ini").write_text("[module/cpu]\ntype = internal/cpu\n", encoding="utf-8")
    config.write_text("[bar/main]\nwidth = 100%\ninclude-file = modules.ini\n", encoding="utf-8")
    found = paths.discover("polybar", env=env_for(home), home=str(home))
    assert [p.name for p in found.files] == ["config.ini", "modules.ini"]


def test_polybar_include_directory_is_alphabetical(home: Path) -> None:
    config = write_config(home, "polybar")
    parts = config.parent / "conf.d"
    parts.mkdir()
    for name in ("b.ini", "a.ini"):
        (parts / name).write_text(f"; {name}\n", encoding="utf-8")
    config.write_text(
        "[bar/main]\ninclude-directory = conf.d\n", encoding="utf-8"
    )
    found = paths.discover("polybar", env=env_for(home), home=str(home))
    assert [p.name for p in found.files] == ["config.ini", "a.ini", "b.ini"]


def test_picom_include_is_resolved_next_to_the_config(home: Path) -> None:
    config = write_config(home, "picom")
    (config.parent / "extra.conf").write_text("frame-opacity = 0.8;\n", encoding="utf-8")
    config.write_text('vsync = true;\n@include "extra.conf"\n', encoding="utf-8")
    found = paths.discover("picom", env=env_for(home), home=str(home))
    assert [p.name for p in found.files] == ["picom.conf", "extra.conf"]


def test_dunst_drop_ins_are_followed(home: Path) -> None:
    config = write_config(home, "dunst")
    drop = Path(str(config) + ".d")
    drop.mkdir()
    (drop / "10-colours.conf").write_text("[urgency_low]\n    background = \"#111111\"\n", encoding="utf-8")
    found = paths.discover("dunst", env=env_for(home), home=str(home))
    assert [p.name for p in found.files] == ["dunstrc", "10-colours.conf"]


def test_an_explicit_path_from_the_app_settings_wins(home: Path, tmp_path: Path) -> None:
    elsewhere = tmp_path / "somewhere" / "my-i3-config"
    elsewhere.parent.mkdir()
    elsewhere.write_text("gaps inner 3\n", encoding="utf-8")
    write_config(home, "i3")
    found = paths.discover(
        "i3", env=env_for(home), home=str(home), overrides={"i3": str(elsewhere)}
    )
    assert found.primary == elsewhere
    assert any("set by hand" in note for note in found.notes)


def test_an_explicit_path_that_does_not_exist_is_reported(home: Path, tmp_path: Path) -> None:
    found = paths.discover(
        "i3",
        env=env_for(home),
        home=str(home),
        overrides={"i3": str(tmp_path / "gone")},
    )
    assert found.exists is False
    assert any("does not exist" in note for note in found.notes)


def test_unknown_tool_is_rejected(home: Path) -> None:
    with pytest.raises(ValueError):
        paths.discover("sway", env=env_for(home), home=str(home))


def test_candidate_lists_match_each_tool_documentation(home: Path) -> None:
    i3 = paths.candidates("i3", env=env_for(home), home=str(home))
    assert i3[0] == home / ".config/i3/config"
    assert i3[1] == home / ".i3/config"
    picom = paths.candidates("picom", env=env_for(home), home=str(home))
    assert picom[:2] == [home / ".config/picom.conf", home / ".config/picom/picom.conf"]
    polybar = paths.candidates("polybar", env=env_for(home), home=str(home))
    assert polybar[:2] == [
        home / ".config/polybar/config",
        home / ".config/polybar/config.ini",
    ]
    dunst = paths.candidates("dunst", env=env_for(home), home=str(home))
    assert dunst[0] == home / ".config/dunst/dunstrc"
