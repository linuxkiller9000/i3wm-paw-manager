"""The wallpaper: setters, the commands they get, and the root pixmap check.

There is no X server here, so the setter is a fake that records its argv and the
pixmap check is a value. What is real is everything the app decides: which flags
a build of a setter can take, what a missing image does to a plan, and what
happens to the record when the setter fails.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from i3paw.assets import AssetGate
from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.tools.wallpaper import (
    Setter,
    Wallpaper,
    WallpaperSession,
    detect,
    launch_in_i3,
    managers_running,
    root_pixmap,
)

from conftest import FIXTURES

IMAGE = str((FIXTURES / "images" / "wall.png").resolve())


def cp(argv, code=0, out="", err=""):
    return subprocess.CompletedProcess(list(argv), code, out, err)


def setters() -> dict[str, Setter]:
    return {
        "feh": Setter("feh", "/usr/bin/feh", ("fill", "scale", "max", "tile", "center"), False, "order", "feh 3.13.1"),
        "xwallpaper": Setter(
            "xwallpaper", "/usr/bin/xwallpaper", ("fill", "scale", "max", "tile", "center"), False, "name", "xwallpaper 0.7.6"
        ),
        "hsetroot": Setter("hsetroot", "/usr/bin/hsetroot", ("fill", "scale", "max", "tile", "center"), True, "name", "hsetroot"),
    }


class Recorder:
    """A stand-in for the setter: records argv, and answers with a code."""

    def __init__(self, code: int = 0, err: str = "") -> None:
        self.calls: list[list[str]] = []
        self.code = code
        self.err = err

    def __call__(self, argv):
        self.calls.append(list(argv))
        return cp(argv, self.code, "", self.err)


def state_file(tmp_path: Path, text: str | None = None) -> Path:
    path = tmp_path / "i3paw" / "wallpaper.ini"
    path.parent.mkdir(parents=True, exist_ok=True)
    if text is not None:
        path.write_text(text)
    else:
        # The record names a real file, so a test about a mode change is not
        # also a test about a missing image.
        path.write_text(
            "# i3paw: the wallpaper this app set.\n"
            "[wallpaper]\n"
            "setter = feh\n"
            "mode = fill\n"
            f"image = {IMAGE}\n"
            "colour =\n"
        )
    return path


def session(tmp_path: Path, path: Path | None = None, **kw) -> WallpaperSession:
    kw.setdefault("setters", setters())
    kw.setdefault("run", Recorder())
    kw.setdefault("pixmap", lambda: "0x1a00006")
    kw.setdefault("env", {"DISPLAY": ":0"})
    kw.setdefault("gate", AssetGate(roots=[FIXTURES / "icons"]))
    return WallpaperSession(
        path or state_file(tmp_path),
        Guard(data_root=tmp_path / "data", git=True),
        **kw,
    )


# -- detection -----------------------------------------------------------
def test_feh_is_detected_with_its_five_modes_and_the_xinerama_note():
    found = detect(which=lambda name: "/usr/bin/feh" if name == "feh" else None, run=lambda argv: cp(argv, 0, "feh version 3.13.1\n"))
    assert set(found) == {"feh"}
    assert found["feh"].modes == ("fill", "scale", "max", "tile", "center")
    assert found["feh"].per_output == "order"
    assert "Xinerama order" in found["feh"].detail


def test_a_current_hsetroot_can_cover_and_address_an_output():
    help_text = "  --cover image\n  --fill image\n  --full image\n  --tile image\n  --center image\n  --solid color\n  --output name\n"
    found = detect(
        which=lambda name: "/usr/bin/hsetroot" if name == "hsetroot" else None,
        run=lambda argv: cp(argv, 0, help_text),
    )
    assert found["hsetroot"].modes == ("fill", "scale", "max", "tile", "center")
    assert found["hsetroot"].colour is True
    assert found["hsetroot"].per_output == "name"


def test_an_old_hsetroot_that_cannot_cover_is_reported_that_way():
    help_text = "  -fill image\n  -full image\n  -tile image\n  -center image\n  -solid color\n"
    found = detect(
        which=lambda name: "/usr/bin/hsetroot" if name == "hsetroot" else None,
        run=lambda argv: cp(argv, 0, help_text),
    )
    assert "fill" not in found["hsetroot"].modes
    assert found["hsetroot"].per_output == "none"
    assert "no cover flag" in found["hsetroot"].detail


def test_nothing_installed_is_an_empty_detection():
    assert detect(which=lambda name: None, run=lambda argv: cp(argv, 0, "")) == {}


# -- the commands --------------------------------------------------------
def test_feh_is_run_with_no_fehbg_so_it_cannot_write_a_second_file(qapp, tmp_path):
    session_ = session(tmp_path)
    state = Wallpaper("feh", "max", IMAGE)
    (argv,) = session_.command(state, session_.setters["feh"])
    assert argv == ["/usr/bin/feh", "--no-fehbg", "--bg-max", IMAGE]


def test_xwallpaper_addresses_each_output_by_name(qapp, tmp_path):
    session_ = session(tmp_path)
    state = Wallpaper("xwallpaper", "fill", IMAGE, outputs={"HDMI-1": (IMAGE, "fill"), "DP-1": (IMAGE, "center")})
    (argv,) = session_.command(state, session_.setters["xwallpaper"])
    assert argv == [
        "/usr/bin/xwallpaper",
        "--output", "HDMI-1", "--zoom", IMAGE,
        "--output", "DP-1", "--center", IMAGE,
    ]


def test_a_solid_colour_is_only_possible_with_hsetroot(qapp, tmp_path):
    session_ = session(tmp_path)
    state = Wallpaper("hsetroot", "fill", colour="#1e1e2e")
    assert session_.command(state, session_.setters["hsetroot"]) == [
        ["/usr/bin/hsetroot", "--solid", "#1e1e2e"]
    ]
    state = Wallpaper("feh", "fill", colour="#1e1e2e")
    assert session_.command(state, session_.setters["feh"]) == []


def test_a_mode_the_build_cannot_do_produces_no_command(qapp, tmp_path):
    session_ = session(tmp_path)
    old = Setter("hsetroot", "/usr/bin/hsetroot", ("scale", "max"), True, "none")
    session_.setters["hsetroot"] = old
    assert session_.command(Wallpaper("hsetroot", "fill", IMAGE), old) == []


# -- what the i3 config already runs -------------------------------------
def test_a_wallpaper_command_in_the_i3_config_is_found_with_its_line(tmp_path):
    config = tmp_path / "config"
    config.write_text(
        "font pango:monospace 9\n"
        "exec --no-startup-id feh --bg-fill /home/x/wall.png\n"
        "# exec --no-startup-id nitrogen --restore\n"
        "bindsym $mod+Return exec $term\n"
    )
    found = launch_in_i3(Discovery(tool="i3", primary=config, exists=True, files=[config]))
    assert len(found) == 1
    assert found[0].setter == "feh"
    assert found[0].line == 2
    assert found[0].image == "/home/x/wall.png"


def test_a_commented_wallpaper_command_is_not_a_launch(tmp_path):
    config = tmp_path / "config"
    config.write_text("# exec feh --bg-fill /x.png\n")
    assert launch_in_i3(Discovery(tool="i3", primary=config, exists=True, files=[config])) == []


# -- the root pixmap -----------------------------------------------------
def test_the_root_pixmap_is_read_from_xprop(monkeypatch):
    monkeypatch.setenv("DISPLAY", ":0")
    value = root_pixmap(run=lambda argv: cp(argv, 0, "_XROOTPMAP_ID(PIXMAP): pixmap id # 0x1a00006\n"))
    assert value == "0x1a00006"


def test_an_unset_root_pixmap_is_an_empty_answer(monkeypatch):
    monkeypatch.setenv("DISPLAY", ":0")
    assert root_pixmap(run=lambda argv: cp(argv, 0, "_XROOTPMAP_ID:  not found.\n")) == ""


def test_managers_are_found_in_a_fake_proc(tmp_path):
    proc = tmp_path / "proc"
    (proc / "77").mkdir(parents=True)
    (proc / "77" / "comm").write_text("variety\n")
    assert managers_running(proc_root=proc) == ["variety"]


# -- planning ------------------------------------------------------------
def test_an_image_that_is_not_there_is_a_gap_and_not_an_edit(qapp, tmp_path):
    session_ = session(tmp_path)
    assert session_.plan_options({"image": "/nowhere/wall.png"}) is None
    assert session_.gaps and session_.gaps[0].name == "/nowhere/wall.png"


def test_a_plan_writes_the_record_and_keeps_the_comment(qapp, tmp_path):
    session_ = session(tmp_path)
    edit = session_.plan_options({"image": IMAGE, "mode": "max"})
    assert edit is not None
    assert "mode = max" in edit.after
    assert "# i3paw: the wallpaper this app set." in edit.after


def test_a_setter_that_is_not_installed_is_refused_by_the_check(qapp, tmp_path):
    session_ = session(tmp_path)
    edit = session_.plan_options({"mode": "max"})
    session_.setters.pop("feh")
    verdict = session_.validate_edit(edit)
    assert not verdict.ok
    assert "not installed" in verdict.message


def test_a_mode_the_setter_cannot_do_is_refused(qapp, tmp_path):
    session_ = session(tmp_path)
    session_.setters["feh"] = Setter("feh", "/usr/bin/feh", ("fill",), False, "order")
    edit = session_.plan_options({"mode": "tile"})
    verdict = session_.validate_edit(edit)
    assert not verdict.ok
    assert "cannot tile" in verdict.message


def test_a_colour_needs_a_setter_that_can_do_colours(qapp, tmp_path):
    session_ = session(tmp_path)
    edit = session_.plan_options({"colour": "#1e1e2e"})
    verdict = session_.validate_edit(edit)
    assert not verdict.ok
    assert "solid colour" in verdict.message


# -- applying ------------------------------------------------------------
def test_applying_runs_the_setter_and_checks_the_root_pixmap(qapp, tmp_path):
    recorder = Recorder()
    session_ = session(tmp_path, run=recorder)
    result = session_.apply([session_.plan_options({"image": IMAGE, "mode": "max"})])
    assert result.ok, result.reason
    assert recorder.calls == [["/usr/bin/feh", "--no-fehbg", "--bg-max", IMAGE]]
    assert "mode = max" in session_.path.read_text()


def test_a_setter_that_fails_puts_the_record_back(qapp, tmp_path):
    before = session(tmp_path).path.read_text()
    recorder = Recorder(code=1, err="feh: no such file")
    session_ = session(tmp_path, run=recorder)
    result = session_.apply([session_.plan_options({"mode": "max"})])
    assert not result.ok
    assert "no such file" in result.reason
    assert session_.path.read_text() == before


def test_a_setter_that_leaves_no_pixmap_puts_the_record_back(qapp, tmp_path):
    before = session(tmp_path).path.read_text()
    session_ = session(tmp_path, pixmap=lambda: "")
    result = session_.apply([session_.plan_options({"mode": "max"})])
    assert not result.ok
    assert "_XROOTPMAP_ID" in result.reason
    assert session_.path.read_text() == before


def test_without_a_display_the_choice_is_recorded_and_not_applied(qapp, tmp_path):
    recorder = Recorder()
    session_ = session(tmp_path, run=recorder, env={})
    result = session_.apply([session_.plan_options({"mode": "max"})])
    assert result.ok
    assert recorder.calls == []
    assert any("no DISPLAY" in note for note in session_.notes)


def test_the_first_wallpaper_creates_the_record(qapp, tmp_path):
    path = tmp_path / "fresh" / "wallpaper.ini"
    session_ = session(tmp_path, path=path)
    assert not path.exists()
    edit = session_.plan_options({"image": IMAGE, "setter": "feh", "mode": "fill"})
    assert edit is not None
    result = session_.apply([edit])
    assert result.ok, result.reason
    assert path.exists()
    assert "image = " + IMAGE in path.read_text()


def test_a_first_write_whose_setter_fails_leaves_no_record(qapp, tmp_path):
    path = tmp_path / "fresh" / "wallpaper.ini"
    session_ = session(tmp_path, path=path, run=Recorder(code=1, err="boom"))
    edit = session_.plan_options({"image": IMAGE, "setter": "feh", "mode": "fill"})
    result = session_.apply([edit])
    assert not result.ok
    assert not path.exists()


def test_a_warning_says_when_a_manager_will_undo_it(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr("i3paw.tools.wallpaper.managers_running", lambda **kw: ["variety"])
    session_ = session(tmp_path)
    verdict = session_.validate_edit(session_.plan_options({"mode": "max"}))
    assert any("variety" in warning for warning in verdict.warnings)
