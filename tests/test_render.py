"""The preview renderer: the hash contract, the strip, and one real render.

Two kinds of test live here. The first kind is the contract: a committed
picture has to say which candidate it came from and which renderer made it, and
has to be the picture its sidecar describes. Those run everywhere, because they
only read files.

The second kind starts a private X server and renders a desktop. Those are
skipped when Xvfb or i3 is not installed, and they are the only tests in the
suite that need a display: the fixture candidate is small and the screen is
800x600 so the run stays under two seconds.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from i3paw.render import (
    RENDERER_VERSION,
    Candidate,
    RenderFailed,
    check_pair,
    detect,
    discover_candidates,
    render_candidate,
    sidecar as sidecar_module,
    staleness,
)
from i3paw.render.detect import FALLBACK_COMPONENT_LABELS, font_installed, theme_installed
from i3paw.render.draw import BAD, NOTE, OK, WARN, Line, annotate, make_backdrop
from i3paw.render.harness import Sandbox, harness_i3_config
from i3paw.render.sidecar import Sidecar, sha256_file

REPO = Path(__file__).resolve().parents[1]
PREVIEWS = REPO / "previews"

MINIMAL = {
    "i3/config": """# i3 config file (v4)
font pango:DejaVu Sans Mono 9
bindsym Mod4+Return exec alacritty
gaps inner 4
client.focused #89b4fa #89b4fa #1e1e2e #89b4fa #89b4fa
""",
    "picom/picom.conf": 'backend = "xrender";\nshadow = true;\n',
    "polybar/config.ini": """[bar/main]
background = #1e1e2e
foreground = #cdd6f4
height = 22
modules-left = date

[module/date]
type = internal/date
interval = 1
date = "%a %d %b"
time = "%H:%M"
""",
    "dunst/dunstrc": """[global]
frame_width = 1
origin = top-right
font = DejaVu Sans 9

[urgency_normal]
background = "#1e1e2e"
foreground = "#cdd6f4"
""",
}


def make_candidate(folder: Path, files: dict[str, str] | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for rel, text in (files or MINIMAL).items():
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return folder


def have(program: str) -> bool:
    return shutil.which(program) is not None


needs_a_desktop = pytest.mark.skipif(
    not (have("Xvfb") and have("i3") and have("i3-msg") and have("scrot")),
    reason="a render needs Xvfb, i3 and scrot",
)


# -- the contract ----------------------------------------------------------


def test_every_committed_picture_matches_its_candidate_and_its_renderer():
    """The gate the brief asked for: a stale picture fails the build.

    This is what stops a committed preview from describing a candidate that has
    since changed, or a renderer that has since changed what it draws. It never
    compares two pictures with each other.
    """
    candidates = discover_candidates(PREVIEWS / "candidates")
    if not candidates:
        pytest.skip("no committed candidates to check")
    problems: list[str] = []
    for candidate in candidates:
        render = PREVIEWS / "renders" / f"{candidate.name}.json"
        for reason in check_pair(
            render, candidate_sha256=candidate.sha256(), renderer_version=RENDERER_VERSION
        ):
            problems.append(f"{candidate.name}: {reason}")
    assert not problems, "stale previews, re-render with scripts/render-previews:\n" + "\n".join(problems)


def test_a_candidate_that_changed_since_the_render_is_caught(tmp_path):
    candidate = Candidate.load(make_candidate(tmp_path / "look"))
    image = tmp_path / "look.png"
    image.write_bytes(b"not really a png, but a file with bytes")
    record = sidecar_module.build(
        candidate_name=candidate.name,
        candidate_sha256=candidate.sha256(),
        renderer_version=RENDERER_VERSION,
        image_path=image,
        screen=(800, 600),
        tools={},
        fonts={},
        annotations=(),
        timings_ms={},
        nondeterminism=(),
    )
    assert staleness(record, candidate_sha256=candidate.sha256(), renderer_version=RENDERER_VERSION) == ()

    (tmp_path / "look" / "picom" / "picom.conf").write_text('backend = "glx";\n', encoding="utf-8")
    changed = Candidate.load(tmp_path / "look")
    reasons = staleness(changed and record, candidate_sha256=changed.sha256(), renderer_version=RENDERER_VERSION)
    assert reasons and "the candidate changed" in reasons[0]


def test_an_older_renderer_makes_every_picture_stale(tmp_path):
    candidate = Candidate.load(make_candidate(tmp_path / "look"))
    image = tmp_path / "look.png"
    image.write_bytes(b"bytes")
    record = sidecar_module.build(
        candidate_name=candidate.name,
        candidate_sha256=candidate.sha256(),
        renderer_version="0",
        image_path=image,
        screen=(800, 600),
        tools={},
        fonts={},
        annotations=(),
        timings_ms={},
        nondeterminism=(),
    )
    reasons = staleness(record, candidate_sha256=candidate.sha256(), renderer_version=RENDERER_VERSION)
    assert reasons and "the renderer changed" in reasons[0]


def test_a_picture_that_is_not_the_one_described_is_caught(tmp_path):
    image = tmp_path / "look.png"
    image.write_bytes(b"one picture")
    record = sidecar_module.build(
        candidate_name="look",
        candidate_sha256="0" * 64,
        renderer_version=RENDERER_VERSION,
        image_path=image,
        screen=(800, 600),
        tools={},
        fonts={},
        annotations=(),
        timings_ms={},
        nondeterminism=(),
    )
    assert staleness(record, candidate_sha256="0" * 64, renderer_version=RENDERER_VERSION) == ()
    image.write_bytes(b"another picture")
    reasons = staleness(
        record, candidate_sha256="0" * 64, renderer_version=RENDERER_VERSION, image_path=image
    )
    assert reasons and "not the picture the sidecar describes" in reasons[0]


def test_two_different_pictures_of_one_candidate_are_both_fresh(tmp_path):
    """The rule the brief insisted on: renders are never byte-compared.

    Two runs of one candidate produce different bytes, because the bar has a
    clock in it. Both are fresh, because what makes a picture stale is the
    candidate and the renderer, not the pixels.
    """
    candidate = Candidate.load(make_candidate(tmp_path / "look"))
    records = []
    for name, data in (("first.png", b"pixels from 13:45"), ("second.png", b"pixels from 13:46")):
        image = tmp_path / name
        image.write_bytes(data)
        records.append(
            sidecar_module.build(
                candidate_name=candidate.name,
                candidate_sha256=candidate.sha256(),
                renderer_version=RENDERER_VERSION,
                image_path=image,
                screen=(800, 600),
                tools={},
                fonts={},
                annotations=(),
                timings_ms={},
                nondeterminism=(),
            )
        )
    assert records[0].image_sha256 != records[1].image_sha256
    for record in records:
        assert staleness(record, candidate_sha256=candidate.sha256(), renderer_version=RENDERER_VERSION) == ()


def test_a_missing_sidecar_is_named_as_never_rendered(tmp_path):
    candidate = Candidate.load(make_candidate(tmp_path / "look"))
    reasons = check_pair(
        tmp_path / "renders" / "look.json",
        candidate_sha256=candidate.sha256(),
        renderer_version=RENDERER_VERSION,
    )
    assert reasons and "never been rendered" in reasons[0]


def test_the_sidecar_round_trips_through_json(tmp_path):
    image = tmp_path / "look.png"
    image.write_bytes(b"bytes")
    record = sidecar_module.build(
        candidate_name="look",
        candidate_sha256="a" * 64,
        renderer_version=RENDERER_VERSION,
        image_path=image,
        screen=(800, 600),
        tools={"i3": "4.22"},
        fonts={"Inter": "installed"},
        annotations=("one",),
        timings_ms={"total": 1.0},
        nondeterminism=("the clock",),
    )
    path = record.write(tmp_path / "look.json")
    again = Sidecar.read(path)
    assert again == record
    assert json.loads(path.read_text())["candidate_sha256"] == "a" * 64


# -- the candidate ---------------------------------------------------------


def test_the_hash_covers_every_file_in_the_directory(tmp_path):
    root = make_candidate(tmp_path / "look")
    first = Candidate.load(root).sha256()
    assert Candidate.load(root).sha256() == first, "the same directory hashes the same twice"
    (root / "wallpaper.png").write_bytes(b"a wallpaper the look ships")
    assert Candidate.load(root).sha256() != first, "a wallpaper is part of the look"


def test_a_renamed_file_is_a_different_candidate(tmp_path):
    root = make_candidate(tmp_path / "look")
    first = Candidate.load(root).sha256()
    (root / "rofi").mkdir()
    (root / "rofi" / "config.rasi").write_text("* { font: \"Inter 10\"; }\n", encoding="utf-8")
    assert Candidate.load(root).sha256() != first


def test_the_families_a_candidate_names_are_found_in_each_format(tmp_path):
    root = make_candidate(tmp_path / "look")
    (root / "i3" / "config").write_text("font pango:Inter Medium 10\n", encoding="utf-8")
    (root / "polybar" / "config.ini").write_text("[bar/main]\nfont-0 = JetBrains Mono:size=10;2\n", encoding="utf-8")
    (root / "dunst" / "dunstrc").write_text("[global]\nfont = Inter 10\n", encoding="utf-8")
    families = Candidate.load(root).named_fonts()
    assert "Inter Medium" in families
    assert "JetBrains Mono" in families
    assert "Inter" in families


def test_the_themes_a_candidate_names_are_found(tmp_path):
    root = make_candidate(tmp_path / "look")
    (root / "dunst" / "dunstrc").write_text("[global]\nicon_theme = Papirus\n", encoding="utf-8")
    assert ("icons", "Papirus") in Candidate.load(root).named_themes()


def test_exec_lines_are_dropped_from_the_config_the_renderer_runs(tmp_path):
    root = make_candidate(tmp_path / "look")
    (root / "i3" / "config").write_text(
        "# i3 config file (v4)\nexec --no-startup-id polybar main\nexec_always --no-startup-id picom\n"
        "font pango:Inter 10\n",
        encoding="utf-8",
    )
    candidate = Candidate.load(root)
    text, dropped = harness_i3_config(candidate)
    assert len(dropped) == 2
    assert "polybar main" not in text.split("preview harness")[0]
    assert "font pango:Inter 10" in text
    assert "for_window" in text, "the harness's own placement rules are added"


def test_a_candidate_naming_a_key_its_tool_does_not_read_is_checked(tmp_path):
    root = make_candidate(tmp_path / "look")
    (root / "dunst" / "dunstrc").write_text("[global]\nnot_a_dunst_key = 1\n", encoding="utf-8")
    verdicts = Candidate.load(root).validate()
    assert verdicts["dunst"].ok
    assert any("not_a_dunst_key" in warning for warning in verdicts["dunst"].warnings)


def test_the_i3_check_is_i3_itself(tmp_path):
    if not have("i3"):
        pytest.skip("i3 is not installed")
    root = make_candidate(tmp_path / "look")
    (root / "i3" / "config").write_text("# i3 config file (v4)\nthis_is_not_a_command 1\n", encoding="utf-8")
    verdicts = Candidate.load(root).validate(i3_bin=shutil.which("i3"))
    assert verdicts["i3"].checked_by == "i3 -C"
    assert not verdicts["i3"].ok


# -- what the machine has, and what it does not ----------------------------


def test_a_family_nobody_has_is_reported_with_what_would_be_used_instead():
    if not have("fc-match"):
        pytest.skip("fc-match is not installed")
    installed, answer = font_installed("No Such Family 9000")
    assert installed is False
    assert answer, "fc-match always answers; the answer is what the picture would really use"


def test_a_family_that_is_installed_resolves_to_itself():
    if not have("fc-match"):
        pytest.skip("fc-match is not installed")
    installed, answer = font_installed("DejaVu Sans")
    assert installed is True
    assert "dejavu" in answer.lower()


def test_a_theme_with_no_directory_is_missing():
    assert theme_installed("icons", "no-such-icon-theme-here") is False
    assert theme_installed("cursors", "") is False


def test_detection_says_which_terminals_it_could_use():
    detection = detect()
    if detection.terminal is None:
        assert detection.blockers(), "no terminal means the render says so rather than starting"
    else:
        assert detection.has(detection.terminal)


def test_the_component_labels_are_the_preset_engines_when_it_is_installed():
    try:
        from i3paw.presets import components
    except Exception:
        pytest.skip("the preset engine is not installed in this tree")
    assert set(FALLBACK_COMPONENT_LABELS) == set(components.ORDER)
    for component_id, label in FALLBACK_COMPONENT_LABELS.items():
        assert components.label(component_id) == label


# -- the strip -------------------------------------------------------------


def test_the_strip_is_under_the_capture_and_never_over_it(tmp_path, qapp):
    capture = tmp_path / "capture.png"
    backdrop = make_backdrop(capture, (640, 400))
    out = tmp_path / "annotated.png"
    height = annotate(
        backdrop,
        out,
        title="ANNOTATION STRIP - drawn by i3paw, not part of the desktop",
        lines=(Line(WARN, "missing font: Inter"), Line(NOTE, "a note"), Line(BAD, "a failure"), Line(OK, "fine")),
        caption="renderer 1",
    )
    assert height > 0
    from PySide6.QtGui import QImage

    image = QImage(str(out))
    assert (image.width(), image.height()) == (640, 400 + height)


def test_the_strip_is_capped_and_says_how_much_it_left_out(tmp_path, qapp):
    capture = make_backdrop(tmp_path / "capture.png", (640, 320))
    out = tmp_path / "annotated.png"
    many = tuple(Line(NOTE, f"line {number}") for number in range(200))
    height = annotate(capture, out, title="strip", lines=many)
    assert height <= int(320 * 0.26) + 60, "the strip never takes over the picture"


def test_the_backdrop_is_a_png_of_the_screen_size(tmp_path, qapp):
    path = make_backdrop(tmp_path / "backdrop.png", (320, 200))
    from PySide6.QtGui import QImage

    image = QImage(str(path))
    assert (image.width(), image.height()) == (320, 200)


# -- the sandbox -----------------------------------------------------------


def test_the_sandbox_refuses_to_write_outside_itself(tmp_path):
    sandbox = Sandbox.create(parent=tmp_path)
    try:
        sandbox.write(".config/i3/config", "font pango:Inter 10\n")
        assert (sandbox.home / ".config/i3/config").is_file()
        with pytest.raises(RenderFailed):
            sandbox.write("../../escaped", "no")
        assert not (tmp_path / "escaped").exists()
    finally:
        sandbox.remove()


def test_the_sandbox_keeps_the_installed_assets_visible(tmp_path):
    real = tmp_path / "real-home"
    (real / ".local/share/fonts").mkdir(parents=True)
    (real / ".icons").mkdir()
    root = tmp_path / "sandbox-root"
    root.mkdir()
    sandbox = Sandbox.create(parent=root)
    try:
        fresh = Sandbox(sandbox.root / "second", real_home=real)
        assert (fresh.home / ".local/share/fonts").is_symlink()
        assert (fresh.home / ".icons").is_symlink()
        assert fresh.env(":90")["XDG_DATA_HOME"] == str(real / ".local/share")
    finally:
        sandbox.remove()


def test_the_sandbox_hides_configuration_and_the_users_bus(tmp_path, monkeypatch):
    monkeypatch.setenv("I3SOCK", "/tmp/should-not-be-inherited")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/1000/bus")
    sandbox = Sandbox.create(parent=tmp_path)
    try:
        env = sandbox.env(":91")
        assert env["HOME"] == str(sandbox.home)
        assert env["XDG_CONFIG_HOME"] == str(sandbox.home / ".config")
        assert "I3SOCK" not in env
        assert env["DISPLAY"] == ":91"
    finally:
        sandbox.remove()


# -- one real render -------------------------------------------------------


@needs_a_desktop
def test_a_render_writes_a_picture_a_sidecar_and_its_timings(tmp_path):
    candidate_dir = make_candidate(tmp_path / "look")
    result = render_candidate(candidate_dir, out_dir=tmp_path / "renders", screen=(800, 600), settle=0.2)
    assert result.image.is_file() and result.sidecar_path.is_file()
    record = Sidecar.read(result.sidecar_path)
    assert record.candidate == "look"
    assert record.candidate_sha256 == Candidate.load(candidate_dir).sha256()
    assert record.renderer_version == RENDERER_VERSION
    assert record.screen == (800, 600)
    assert record.image_sha256 == sha256_file(result.image)
    assert record.image_size == (800, 600 + int(record.timings_ms["strip_px"]))
    assert record.timings_ms["total"] > 0
    assert record.annotations, "a picture always says what it could not show"
    assert record.tools["i3"], "the sidecar records which i3 drew it"
    assert record.nondeterminism, "a render says why it is not reproducible"


@needs_a_desktop
def test_a_render_does_not_run_the_candidates_exec_lines(tmp_path):
    candidate_dir = make_candidate(
        tmp_path / "look",
        {**MINIMAL, "i3/config": MINIMAL["i3/config"] + "exec --no-startup-id touch " + str(tmp_path / "ran") + "\n"},
    )
    render_candidate(candidate_dir, out_dir=tmp_path / "renders", screen=(800, 600), settle=0.2)
    assert not (tmp_path / "ran").exists(), "a candidate is data, not a script"


@needs_a_desktop
def test_a_render_says_when_it_had_no_compositor(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/nonexistent")
    detection = detect()
    assert detection.ok is False
    with pytest.raises(Exception):
        render_candidate(make_candidate(tmp_path / "look"), out_dir=tmp_path / "renders")


def test_every_shipped_look_has_a_preview_tied_to_the_look_file():
    """A look that changes without its preview being re-rendered fails here.

    The picture is the promise that the look was seen; the hashes make the
    promise checkable. The candidate hash catches a look whose values changed,
    and the look file's own hash catches the case where the preview script was
    never run at all.
    """
    from i3paw.presets import store
    from i3paw.render import candidates_dir, discover_candidates, previews_root
    from i3paw.render.sidecar import sha256_file

    record = json.loads((previews_root() / "looks.json").read_text(encoding="utf-8"))
    found = {candidate.name: candidate for candidate in discover_candidates(candidates_dir())}
    looks = {look.id: look for look in store.shipped_looks()}
    assert set(record["looks"]) == set(looks)
    for name, look in looks.items():
        recorded = record["looks"][name]
        assert recorded["look_sha256"] == sha256_file(look.path), (
            f"{name} changed since its preview was made: run scripts/make-candidates.py "
            "and scripts/render-previews"
        )
        assert name in found, f"no candidate for {name}"
        assert recorded["candidate_sha256"] == found[name].sha256(), (
            f"the candidate for {name} does not match what was rendered"
        )
        picture = previews_root().parent / recorded["render"]
        assert picture.exists(), f"{name} has no picture at {recorded['render']}"
