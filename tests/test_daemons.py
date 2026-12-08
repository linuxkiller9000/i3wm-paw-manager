"""Which notification daemon is running, read from a fake /proc.

The app edits dunst's files whether or not dunst is the daemon in charge, so the
only useful thing to say is what it actually found. These tests pin that: a name
it knows, a name it does not, and nothing running at all.
"""

from __future__ import annotations

from pathlib import Path

from i3paw.config import daemons


def fake_proc(root: Path, names: dict[int, str]) -> Path:
    for pid, name in names.items():
        folder = root / str(pid)
        folder.mkdir(parents=True)
        (folder / "comm").write_text(name + "\n")
    return root


def test_a_known_daemon_is_found_by_its_process_name(tmp_path):
    proc = fake_proc(tmp_path / "proc", {101: "dunst", 202: "bash"})
    found = daemons.running(proc)
    assert [daemon.name for daemon in found] == ["dunst"]
    assert found[0].pids == (101,)


def test_another_daemon_is_named_and_dunst_is_reported_missing(tmp_path):
    proc = fake_proc(tmp_path / "proc", {303: "mako"})
    text = daemons.summary(proc=proc)
    assert "dunst is not running" in text
    assert "mako is" in text


def test_nothing_running_is_reported_as_nothing_found(tmp_path):
    proc = fake_proc(tmp_path / "proc", {404: "bash"})
    text = daemons.summary(proc=proc)
    assert "No dunst process is running" in text
    assert "no other notification daemon this app knows" in text


def test_dunst_running_means_nothing_to_say(tmp_path):
    proc = fake_proc(tmp_path / "proc", {505: "dunst"})
    assert daemons.summary(proc=proc) == ""


def test_a_process_name_the_app_does_not_know_is_not_guessed(tmp_path):
    proc = fake_proc(tmp_path / "proc", {606: "some-notifier"})
    assert daemons.running(proc) == []


def test_only_config_files_that_exist_are_reported(tmp_path):
    home = tmp_path / "home"
    (home / ".config" / "dunst").mkdir(parents=True)
    (home / ".config" / "dunst" / "dunstrc").write_text("[global]\n")
    found = daemons.config_files("dunst", env={"HOME": str(home)})
    assert [path.name for path in found] == ["dunstrc"]
    assert daemons.config_files("mako", env={"HOME": str(home)}) == []
