"""A config with no bar block, or a bar with no colours, gets one instead of a refusal.

Someone running polybar has no i3 bar at all, so the bar page is dead for
exactly the user this app is for if the plan refuses to create the block. The
block and the colours section are created as their own lines, and nothing that
already exists is touched.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.tools.i3 import I3Session
from i3paw.ui.bar_page import BarPage

NO_BAR = """# my config
set $mod Mod4
bindsym $mod+Return exec alacritty
"""

BAR_WITHOUT_COLOURS = """# my config
set $mod Mod4

bar {
    status_command i3status
    tray_output primary
}
"""

BAR_WITH_A_COLOUR = """bar {
    colors {
        background #111111
    }
}
"""


def session_for(tmp_path: Path, text: str, i3_bin: str | None = None) -> I3Session:
    folder = tmp_path / "i3"
    folder.mkdir(exist_ok=True)
    path = folder / "config"
    path.write_text(text)
    discovery = Discovery(tool="i3", primary=path, exists=True, files=[path])
    return I3Session(discovery, Guard(data_root=tmp_path / "data", git=True), i3_bin=i3_bin)


def test_a_bar_key_on_a_config_with_no_bar_block_creates_the_block(qapp, tmp_path):
    session = session_for(tmp_path, NO_BAR)
    page = BarPage(session)
    next(row for row in page.rows if row.key() == "height").control.setValue(30)
    edits = session.plan_mixed(changes=page.changes())
    assert len(edits) == 1
    assert edits[0].after == NO_BAR + "\nbar {\n    height 30\n}\n"
    diff = edits[0].diff
    assert "+bar {" in diff, "the block has to show as new structure in the diff"
    assert "+    height 30" in diff


def test_a_bar_colour_on_a_bar_with_no_colours_section_creates_the_section(qapp, tmp_path):
    session = session_for(tmp_path, BAR_WITHOUT_COLOURS)
    page = BarPage(session)
    row = next(r for r in page.colour_rows if r.setting.name == "background")
    assert not row.present, "the fixture is meant to have no background colour"
    for button in row.buttons.values():
        button.set_value("#1e1e2e")
    assert page.colours() == [(row.setting, "#1e1e2e")]
    edits = session.plan_mixed(colours=page.colours())
    assert len(edits) == 1
    assert "+    colors {" in edits[0].diff
    assert "+        background #1e1e2e" in edits[0].diff
    # the keys the bar already had are untouched
    assert "    status_command i3status\n    tray_output primary\n" in edits[0].after


def test_a_colour_the_file_has_is_edited_where_it_is(qapp, tmp_path):
    session = session_for(tmp_path, BAR_WITH_A_COLOUR)
    page = BarPage(session)
    row = next(r for r in page.colour_rows if r.setting.name == "background")
    assert row.present
    row.buttons["background"].set_value("#222222")
    edits = session.plan_mixed(colours=page.colours())
    assert len(edits) == 1
    assert edits[0].after == "bar {\n    colors {\n        background #222222\n    }\n}\n"
    assert "+    colors {" not in edits[0].diff, "the section already existed"


def test_an_untouched_colour_row_stages_nothing(qapp, tmp_path):
    session = session_for(tmp_path, BAR_WITHOUT_COLOURS)
    page = BarPage(session)
    assert page.colours() == []


def test_i3_accepts_a_config_whose_bar_block_was_created(qapp, tmp_path):
    """The block the plan writes has to be a config i3 starts with."""
    i3_bin = shutil.which("i3") or (
        "/tmp/i3root/bin/i3" if Path("/tmp/i3root/bin/i3").exists() else None
    )
    if not i3_bin:
        pytest.skip("no i3 binary here to check the created block with")
    session = session_for(tmp_path, NO_BAR, i3_bin=i3_bin)
    page = BarPage(session)
    next(row for row in page.rows if row.key() == "height").control.setValue(30)
    row = next(r for r in page.colour_rows if r.setting.name == "background")
    for button in row.buttons.values():
        button.set_value("#1e1e2e")
    edits = session.plan_mixed(changes=page.changes(), colours=page.colours())
    assert len(edits) == 1
    verdicts = [session.validate_edit(edit) for edit in edits]
    assert all(v.ok for v in verdicts), verdicts[0].message
    assert verdicts[0].checked_by == "i3 -C"
