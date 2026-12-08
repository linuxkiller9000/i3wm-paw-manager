"""The asset gate: resolve, compare, and say what came back.

The compare is the whole point, so most of these tests are about the difference
between "the check ran and the thing is there" and "the check ran and answered
something else", which is the case that silently writes a name a machine cannot
honour.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from i3paw.assets import (
    CURSOR,
    FONT,
    ICON,
    UNCHECKED,
    WALLPAPER,
    AssetGate,
    family_of,
)
from i3paw.assets.gate import _Run

from conftest import FIXTURES


@pytest.fixture
def fontfile(tmp_path: Path) -> Path:
    """A file that stands in for a font: the gate checks the file is there."""
    path = tmp_path / "Inter.ttf"
    path.write_bytes(b"\x00\x01\x00\x00font")
    return path


def run_with(text: str, code: int = 0):
    def run(argv):
        return _Run(text, "", code)

    return run


def gate(**kw) -> AssetGate:
    """A gate whose icon roots are the fixtures and whose PATH has fc-match."""
    kw.setdefault("roots", [FIXTURES / "icons"])
    kw.setdefault("which", lambda name: f"/usr/bin/{name}")
    return AssetGate(**kw)


# -- fonts ---------------------------------------------------------------
def test_a_family_fontconfig_does_not_know_is_missing_not_substituted():
    resolved = "DejaVu Sans|/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf\n"
    asset = gate(run=run_with(resolved)).font("Inter")
    assert asset.status == "missing"
    assert asset.resolved == "DejaVu Sans"
    assert "not \"Inter\"" in asset.detail


def test_a_family_that_resolves_to_itself_is_installed(fontfile):
    asset = gate(run=run_with(f"Inter|{fontfile}\n")).font("Inter")
    assert asset.ok
    assert asset.path.endswith("Inter.ttf")


def test_the_family_is_compared_without_case_or_extra_spaces(fontfile):
    assert gate(run=run_with(f"jetbrains  mono|{fontfile}\n")).font("JetBrains Mono").ok


def test_the_first_family_of_a_multi_family_answer_is_the_one_compared(fontfile):
    assert gate(run=run_with(f"Inter,Inter Display|{fontfile}\n")).font("Inter").ok


def test_without_fontconfig_the_answer_is_unchecked_not_missing():
    asset = AssetGate(which=lambda name: None).font("Inter")
    assert asset.status == UNCHECKED
    assert "fc-match" in asset.detail


def test_a_font_named_by_fontconfig_whose_file_is_gone_is_missing():
    resolved = "Inter|/nowhere/Inter.ttf\n"
    assert gate(run=run_with(resolved)).font("Inter").status == "missing"


def test_fc_match_failing_is_unchecked():
    asset = gate(run=run_with("", code=1)).font("Inter")
    assert asset.status == UNCHECKED


def test_the_real_fc_match_answers_a_nonsense_family_with_something_else():
    """The claim the whole gate rests on, checked against the real tool.

    On this machine fontconfig answers any name it does not know with a
    substitute, which is why the exit code is not the check.
    """
    real = AssetGate()
    if not real.which("fc-match"):
        pytest.skip("fontconfig is not installed here")
    asset = real.font("I3paw Family That Cannot Exist 9000")
    assert asset.status == "missing"
    assert asset.resolved, "fc-match always answers something"


def test_a_font_string_is_checked_by_its_family(fontfile):
    assert family_of("Inter 10") == ("Inter", "10")
    assert family_of("JetBrains Mono 9") == ("JetBrains Mono", "9")
    assert family_of("Inter") == ("Inter", "")
    assert gate(run=run_with(f"Inter|{fontfile}\n")).font_string("Inter 10").ok


# -- icon and cursor themes ----------------------------------------------
def test_an_icon_theme_is_a_directory_with_an_index_theme():
    g = gate()
    assert g.icon_theme("Adwaita-like").ok
    assert g.icon_theme("Adwaita-like").path.endswith("Adwaita-like")
    missing = g.icon_theme("Papirus")
    assert missing.status == "missing"
    assert "Adwaita-like" not in missing.detail or "no theme called" in missing.detail


def test_a_cursor_theme_needs_a_cursors_directory_with_something_in_it():
    g = gate()
    assert g.cursor_theme("Bibata-like").ok
    assert g.cursor_theme("Adwaita-like").status == "missing"


def test_the_default_cursor_theme_is_followed_to_the_theme_it_inherits(tmp_path):
    root = tmp_path / "icons"
    (root / "default").mkdir(parents=True)
    (root / "default" / "index.theme").write_text("[Icon Theme]\nInherits=Bibata\n")
    (root / "Bibata" / "cursors").mkdir(parents=True)
    (root / "Bibata" / "cursors" / "left_ptr").write_text("")
    asset = AssetGate(roots=[root]).cursor_theme("default")
    assert asset.ok
    assert asset.resolved == "Bibata"


def test_the_theme_lists_come_from_the_roots_in_order(tmp_path):
    root = tmp_path / "icons"
    (root / "One").mkdir(parents=True)
    (root / "One" / "index.theme").write_text("[Icon Theme]\n")
    g = AssetGate(roots=[root])
    assert g.icon_themes() == ["One"]
    assert g.cursor_themes() == []


def test_an_unreadable_directory_on_the_path_is_not_an_error():
    """A PATH entry that cannot be listed must not raise (found on this machine)."""
    assert AssetGate(env={"PATH": "/root/.cargo/bin"}).which("fc-match") is None


# -- wallpapers ----------------------------------------------------------
def test_a_wallpaper_is_a_file_that_is_really_an_image():
    asset = gate().wallpaper(str(FIXTURES / "images" / "wall.png"))
    assert asset.ok
    assert "png" in asset.detail


def test_a_wallpaper_that_is_not_there_is_missing():
    asset = gate().wallpaper("/nowhere/wall.png")
    assert asset.status == "missing"
    assert "not a file" in asset.detail


def test_a_file_that_is_not_an_image_is_unchecked_not_installed():
    asset = gate().wallpaper(str(FIXTURES / "gtk" / "settings.ini"))
    assert asset.status == UNCHECKED
    assert "not a PNG" in asset.detail


def test_an_empty_file_is_missing(tmp_path):
    empty = tmp_path / "empty.png"
    empty.write_bytes(b"")
    assert gate().wallpaper(str(empty)).status == "missing"


# -- the decision --------------------------------------------------------
def test_gate_hands_back_the_name_only_when_it_is_installed():
    g = gate()
    good = g.gate(ICON, "Adwaita-like")
    assert good.value == "Adwaita-like" and good.gap is None
    bad = g.gate(ICON, "Papirus")
    assert bad.value is None
    assert bad.gap is not None
    assert bad.gap.line().startswith("icon theme Papirus:")


def test_a_mismatch_is_named_as_a_mismatch_not_as_missing():
    resolved = "DejaVu Sans|/usr/share/fonts/dejavu.ttf\n"
    answer = gate(run=run_with(resolved)).gate(FONT, "Inter")
    assert answer.gap.reason == "mismatch"
    assert "DejaVu Sans" in answer.gap.detail


def test_a_kind_the_gate_does_not_check_is_refused():
    with pytest.raises(ValueError):
        gate().check("theme", "anything")


def test_sans_is_an_alias_fontconfig_answers(tmp_path):
    """A stock settings.ini says "Sans 10"; that is a name, not a mistake."""
    fontfile = tmp_path / "DejaVuSans.ttf"
    fontfile.write_text("x", encoding="utf-8")
    asset = gate(run=run_with(f"DejaVu Sans|{fontfile}\n")).font("Sans")
    assert asset.ok
    assert "alias" in asset.detail
    assert asset.resolved == "DejaVu Sans"


def test_a_name_that_is_not_an_alias_is_still_a_mismatch(tmp_path):
    fontfile = tmp_path / "DejaVuSans.ttf"
    fontfile.write_text("x", encoding="utf-8")
    assert not gate(run=run_with(f"DejaVu Sans|{fontfile}\n")).font("Inter").ok


# -- GTK themes -----------------------------------------------------------
def gtk_gate(home: Path) -> AssetGate:
    return AssetGate(env={"HOME": str(home)}, home=home, which=lambda name: f"/usr/bin/{name}")


def test_a_gtk_theme_needs_gtk3_css_inside_its_directory(tmp_path):
    three = tmp_path / ".themes" / "Pawbird"
    (three / "gtk-3.0").mkdir(parents=True)
    (three / "gtk-3.0" / "gtk.css").write_text("/* theme */", encoding="utf-8")
    two = tmp_path / ".themes" / "Pawbird-old"
    (two / "gtk-2.0").mkdir(parents=True)

    gate_here = gtk_gate(tmp_path)
    found = gate_here.gtk_theme("Pawbird")
    assert found.ok and found.source == "gtk-3.0/gtk.css"
    # a theme with only gtk-2.0 in it changes nothing in a GTK3 application
    assert gate_here.gtk_theme("Pawbird-old").missing
    assert gate_here.gtk_theme("Nothing").missing


def test_gtk_themes_are_searched_under_themes_not_icons(tmp_path):
    (tmp_path / ".local" / "share" / "themes" / "Mine" / "gtk-3.0").mkdir(parents=True)
    (tmp_path / ".local" / "share" / "themes" / "Mine" / "gtk-3.0" / "gtk.css").write_text("")
    (tmp_path / ".local" / "share" / "icons" / "Mine" / "gtk-3.0").mkdir(parents=True)
    (tmp_path / ".local" / "share" / "icons" / "Mine" / "gtk-3.0" / "gtk.css").write_text("")
    gate_here = gtk_gate(tmp_path)
    assert gate_here.gtk_theme("Mine").path.endswith("themes/Mine")
    assert [str(root) for root in gate_here.gtk_roots()][:2] == [
        str(tmp_path / ".themes"),
        str(tmp_path / ".local" / "share" / "themes"),
    ]


def test_the_gtk_kind_is_one_the_gate_checks_by_name(tmp_path):
    from i3paw.assets import gate as gate_module

    assert gate_module.GTK in gate_module.KINDS
    assert gtk_gate(tmp_path).check(gate_module.GTK, "Pawbird").kind == gate_module.GTK
