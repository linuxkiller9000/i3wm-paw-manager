"""The GTK settings channel, the XSETTINGS property, and who is in charge.

Two kinds of test here: the parser, driven by a property captured from a real
xfsettingsd under Xvfb, and the session, driven by a fixture settings.ini and a
fake X server, so the daemon behaviour can be exercised without one.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from i3paw.assets import AssetGate
from i3paw.config.backup import Guard
from i3paw.tools.gtk import (
    GtkSession,
    XSettings,
    gtk_theme_asset,
    parse_settings_property,
    read_xsettings,
    root_children,
)

from conftest import FIXTURES

PROPERTY = (FIXTURES / "xsettings" / "xfsettingsd.txt").read_text()

XWININFO = """xwininfo: Window id: 0x50d (the root window) (has no name)

  Root window id: 0x50d (the root window) (has no name)
  Parent window id: 0x0 (none)
     3 children:
     0x200003 (has no name): ()  10x10+0+0  +0+0
     0x200002 (has no name): ()  1x1+-1+-1  +-1+-1
     0x200001 "xfsettingsd": ("xfsettingsd" "Xfsettingsd")  10x10+10+10  +10+10
"""


def cp(argv, code=0, out="", err=""):
    return subprocess.CompletedProcess(list(argv), code, out, err)


def fake_x_server(argv):
    if argv[:1] == ["xwininfo"]:
        return cp(argv, 0, XWININFO)
    if argv[:2] == ["xprop", "-id"]:
        window, prop = argv[2], argv[4]
        if window == "0x200002" and prop == "_XSETTINGS_SETTINGS":
            return cp(argv, 0, PROPERTY)
        return cp(argv, 0, f"{prop}:  not found.\n")
    return cp(argv, 1, "", "unexpected")


def settings_ini(tmp_path: Path) -> Path:
    path = tmp_path / "gtk-3.0" / "settings.ini"
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / "gtk" / "settings.ini", path)
    return path


def gate() -> AssetGate:
    return AssetGate(roots=[FIXTURES / "icons"], which=lambda name: f"/usr/bin/{name}")


def session(tmp_path: Path, *, state=None, ini: Path | None = None) -> GtkSession:
    path = ini or settings_ini(tmp_path)
    return GtkSession(
        path,
        Guard(data_root=tmp_path / "data", git=True),
        gate=gate(),
        xsettings=lambda: state or XSettings(),
    )


# -- the property parser -------------------------------------------------
def test_the_property_parses_to_the_values_the_daemon_publishes():
    values = parse_settings_property(PROPERTY)
    assert len(values) == 31
    assert values["Net/ThemeName"] == "Greybird"
    assert values["Net/IconThemeName"] == "elementary-xfce-dark"
    assert values["Gtk/FontName"] == "Sans 10"
    assert values["Gtk/CursorThemeSize"] == "0"
    assert values["Gtk/DecorationLayout"] == "menu:minimize,maximize,close"


def test_a_property_with_no_values_is_an_empty_mapping():
    assert parse_settings_property("_XSETTINGS_SETTINGS:  not found.") == {}


# -- finding the manager -------------------------------------------------
def test_the_manager_window_is_found_by_the_property_it_carries(monkeypatch, tmp_path):
    monkeypatch.setenv("DISPLAY", ":99")
    state = read_xsettings(run=fake_x_server)
    assert state.manager == "0x200002"
    assert state.daemon == "xfsettingsd"
    assert "a root window named after a known daemon" in state.via
    assert state.published("gtk-icon-theme-name") == "elementary-xfce-dark"


def test_the_root_selection_atom_is_not_a_root_property(monkeypatch):
    """xprop -root _XSETTINGS_S0 finds nothing, which is why the scan exists."""
    monkeypatch.setenv("DISPLAY", ":99")
    children = root_children(fake_x_server)
    assert [window.id for window in children] == ["0x200003", "0x200002", "0x200001"]


def test_no_display_is_reported_as_no_display(monkeypatch):
    monkeypatch.delenv("DISPLAY", raising=False)
    state = read_xsettings(run=fake_x_server)
    assert not state.running
    assert "DISPLAY" in state.detail


def test_no_manager_window_means_no_daemon(monkeypatch):
    monkeypatch.setenv("DISPLAY", ":99")

    def run(argv):
        if argv[:1] == ["xwininfo"]:
            return cp(argv, 0, XWININFO)
        return cp(argv, 0, "_XSETTINGS_SETTINGS:  not found.\n")

    state = read_xsettings(run=run)
    assert not state.running
    assert "_XSETTINGS_SETTINGS" in state.detail


def test_the_process_is_named_from_net_wm_pid_when_the_window_carries_it(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("DISPLAY", ":99")
    proc = tmp_path / "proc"
    (proc / "4242").mkdir(parents=True)
    (proc / "4242" / "comm").write_text("xsettingsd\n")

    def run(argv):
        if argv[:1] == ["xwininfo"]:
            return cp(argv, 0, XWININFO)
        if argv[:2] == ["xprop", "-id"] and argv[4] == "_NET_WM_PID":
            return cp(argv, 0, "_NET_WM_PID = 4242\n")
        if argv[:2] == ["xprop", "-id"] and argv[4] == "_XSETTINGS_SETTINGS":
            return cp(argv, 0, PROPERTY)
        return cp(argv, 0, "not found.\n")

    state = read_xsettings(run=run, proc_root=proc)
    assert state.daemon == "xsettingsd"
    assert state.pid == 4242
    assert "_NET_WM_PID" in state.via


# -- the session ---------------------------------------------------------
def test_the_page_values_come_out_of_the_file(qapp, tmp_path):
    session_ = session(tmp_path)
    assert session_.exists
    assert session_.raw("gtk-theme-name") == "Greybird"
    assert session_.raw("gtk-icon-theme-name") == "elementary-xfce-dark"


def test_a_key_the_app_does_not_manage_is_listed_and_not_touched(qapp, tmp_path):
    session_ = session(tmp_path)
    keys = [key for key, _reason in session_.unknown_keys()]
    assert "gtk-toolbar-style" in keys
    assert "gtk-menu-images" in keys


def test_planning_a_change_keeps_the_comments_and_the_order(qapp, tmp_path):
    session_ = session(tmp_path)
    edit = session_.plan_options({"gtk-application-prefer-dark-theme": "yes"})
    assert edit is not None
    assert "# Written by xfce4-appearance-settings" in edit.after
    assert "gtk-application-prefer-dark-theme=true" in edit.after
    assert edit.after.index("gtk-theme-name") < edit.after.index(
        "gtk-application-prefer-dark-theme"
    )


def test_a_boolean_is_written_the_way_gtk_spells_it(qapp, tmp_path):
    session_ = session(tmp_path)
    edit = session_.plan_options({"gtk-enable-animations": "no"})
    assert "gtk-enable-animations=false" in edit.after


def test_an_icon_theme_that_is_not_installed_is_not_written(qapp, tmp_path):
    session_ = session(tmp_path)
    assert session_.plan_options({"gtk-icon-theme-name": "Papirus"}) is None
    assert [gap.name for gap in session_.gaps] == ["Papirus"]
    assert "no theme called Papirus" in session_.gaps[0].detail


def test_an_installed_icon_theme_is_written(qapp, tmp_path):
    session_ = session(tmp_path)
    edit = session_.plan_options({"gtk-icon-theme-name": "Bibata-like"})
    assert "gtk-icon-theme-name=Bibata-like" in edit.after
    assert session_.gaps == []


def test_a_missing_gtk_theme_is_reported_with_the_reason(qapp, tmp_path):
    asset = gtk_theme_asset("NoSuchTheme", home=tmp_path)
    assert asset.status == "missing"
    assert "no gtk-3.0/gtk.css" not in asset.detail or "no theme called" in asset.detail


def test_a_gtk_theme_without_a_gtk3_style_is_a_mismatch(qapp, tmp_path):
    theme = tmp_path / ".themes" / "OldTheme"
    (theme / "gtk-2.0").mkdir(parents=True)
    asset = gtk_theme_asset("OldTheme", home=tmp_path)
    assert not asset.ok
    assert "no gtk-3.0/gtk.css" in asset.detail


def test_a_font_size_change_lands_even_when_the_family_is_missing(qapp, tmp_path):
    """The font rule: the size is a real change, the family is not ours to set."""
    session_ = session(tmp_path)
    session_.gate = AssetGate(which=lambda name: None)  # nothing can be checked
    edit = session_.plan_options({"gtk-font-name": "Sans 12"})
    assert edit is not None
    assert "gtk-font-name=Sans 12" in edit.after


def test_a_new_font_family_that_is_not_installed_is_not_written(qapp, tmp_path):
    session_ = session(tmp_path)

    def run(argv):
        from i3paw.assets.gate import _Run

        return _Run("DejaVu Sans|/usr/share/fonts/dejavu.ttf\n", "", 0)

    session_.gate = AssetGate(roots=[FIXTURES / "icons"], run=run, which=lambda n: "/usr/bin/fc-match")
    assert session_.plan_options({"gtk-font-name": "Inter 10"}) is None
    assert "Inter" in session_.gaps[0].name


def test_validation_refuses_a_theme_this_edit_introduces(qapp, tmp_path):
    session_ = session(tmp_path)
    edit = session_.plan_options({"gtk-icon-theme-name": "Bibata-like"})
    broken = type(edit)(edit.path, edit.before, edit.after.replace("Bibata-like", "Papirus"), "x", edit.state)
    verdict = session_.validate_edit(broken)
    assert not verdict.ok
    assert "Papirus" in verdict.message


def test_validation_does_not_block_an_unrelated_change_over_an_old_value(qapp, tmp_path):
    """A theme already in the file is the file's business, not this edit's."""
    session_ = session(tmp_path)
    edit = session_.plan_options({"gtk-application-prefer-dark-theme": "yes"})
    assert session_.validate_edit(edit).ok


def test_applying_writes_the_file_keeps_a_backup_and_commits(qapp, tmp_path):
    session_ = session(tmp_path)
    edit = session_.plan_options({"gtk-icon-theme-name": "Bibata-like"})
    result = session_.apply([edit])
    assert result.ok, result.reason
    assert "gtk-icon-theme-name=Bibata-like" in session_.path.read_text()
    backup = session_.path.with_name(session_.path.name + ".bak")
    assert backup.is_file(), "the previous file is kept once"
    assert "elementary-xfce-dark" in backup.read_text()
    assert result.commit is not None


def test_a_file_that_is_not_there_is_reported_and_not_created(qapp, tmp_path):
    session_ = GtkSession(tmp_path / "gtk-3.0" / "settings.ini", None, gate=gate())
    assert not session_.exists
    with pytest.raises(ValueError, match="does not exist"):
        session_.plan_options({"gtk-theme-name": "Greybird"})


# -- the claim -----------------------------------------------------------
def test_with_no_daemon_the_file_is_what_gtk_reads(qapp, tmp_path):
    session_ = session(tmp_path)
    claim = session_.claim({"gtk-icon-theme-name": "Bibata-like"})
    assert claim[0][1] == "fallback"
    assert "reads" in claim[0][2]


def test_a_daemon_publishing_the_same_value_confirms_it(qapp, tmp_path):
    state = XSettings(
        manager="0x2", daemon="xfsettingsd", values={"Net/IconThemeName": "Bibata-like"}
    )
    session_ = session(tmp_path, state=state)
    assert session_.claim({"gtk-icon-theme-name": "Bibata-like"})[0][1] == "confirmed"


def test_a_daemon_publishing_another_value_is_not_claimed_as_taken(qapp, tmp_path):
    state = XSettings(
        manager="0x2", daemon="xfsettingsd", values={"Net/IconThemeName": "elementary-xfce-dark"}
    )
    session_ = session(tmp_path, state=state)
    key, verdict, sentence = session_.claim({"gtk-icon-theme-name": "Bibata-like"})[0]
    assert verdict == "overridden"
    assert "elementary-xfce-dark" in sentence
    assert session_.gaps and session_.gaps[0].reason == "mismatch"


def test_a_daemon_that_does_not_publish_the_key_is_unverified(qapp, tmp_path):
    state = XSettings(manager="0x2", daemon="xsettingsd", values={})
    session_ = session(tmp_path, state=state)
    assert session_.claim({"gtk-theme-name": "Greybird"})[0][1] == "unverified"


def test_validation_warns_when_a_daemon_owns_xsettings(qapp, tmp_path):
    state = XSettings(manager="0x2", daemon="xfsettingsd", values={})
    session_ = session(tmp_path, state=state)
    edit = session_.plan_options({"gtk-application-prefer-dark-theme": "yes"})
    verdict = session_.validate_edit(edit)
    assert verdict.ok
    assert any("xfsettingsd owns XSETTINGS" in warning for warning in verdict.warnings)
