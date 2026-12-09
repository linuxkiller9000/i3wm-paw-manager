"""The live half of the notifications page: what dunst is doing, and what it can be told.

dunstctl's subcommands differ between versions: 1.5 has no ``count`` and no
``history``, 1.7 has both. The control reads them from ``dunstctl --help``
rather than assuming, so the tests here are mostly about what happens when a
question cannot be asked: the answer is None and the reason, never a zero or a
"no" that would read like a fact.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.tools.dunst import DunstControl, DunstSession, Live, Probe
from i3paw.ui.dunst_page import DunstPage

from conftest import FIXTURES

HELP_15 = """Usage: dunstctl <command> [parameters]
Commands:
  action                         Perform the default action
  close                          Close the last notification
  close-all                      Close the all notifications
  history-pop                    Pop one notification from history
  is-paused                      Check if dunst is running or paused
  set-paused [true|false|toggle] Set the pause status
  debug                          Print debugging information
  help                           Show this help
"""

HELP_17 = HELP_15.replace(
    "  debug",
    "  count [displayed|waiting|history]  Count notifications\n"
    "  debug",
)


class Runner:
    """A stand-in for the machine: answers per command, and records the asks."""

    def __init__(self, answers: dict[tuple[str, ...], Probe] | None = None, paths: dict[str, str] | None = None) -> None:
        self.answers = answers or {}
        self.paths = paths if paths is not None else {"dunstctl": "/usr/bin/dunstctl"}
        self.calls: list[tuple[str, ...]] = []

    def which(self, name: str) -> str | None:
        return self.paths.get(name)

    def run(self, argv, env=None) -> Probe:
        self.calls.append(tuple(argv))
        key = tuple(argv[1:]) if Path(argv[0]).name == "dunstctl" else tuple(argv)
        if key in self.answers:
            return self.answers[key]
        return Probe(tuple(argv), 0, "", "")


def control(runner: Runner, running: bool = True) -> DunstControl:
    return DunstControl(which=runner.which, run=runner.run, env={}, running=lambda: running)


def help_probe(text: str) -> Probe:
    return Probe(("dunstctl", "--help"), 0, text, "")


def test_a_dunst_that_is_not_running_says_so_and_offers_nothing():
    runner = Runner()
    live = control(runner, running=False).live()

    assert live.running is False
    assert "no dunst process is running" in live.note
    assert live.can("close-all") is False
    assert live.state_line().startswith("dunst is not running")


def test_the_subcommands_come_from_its_own_help_rather_than_a_list_in_the_app():
    old = Runner({("--help",): help_probe(HELP_15)})
    new = Runner({("--help",): help_probe(HELP_17)})

    assert "count" not in control(old).commands()
    assert "history-pop" in control(old).commands()
    assert "count" in control(new).commands()


def test_pause_state_is_read_when_it_can_be_asked_and_none_when_it_cannot():
    runner = Runner(
        {
            ("--help",): help_probe(HELP_17),
            ("is-paused",): Probe(("dunstctl", "is-paused"), 0, "true\n", ""),
        }
    )
    assert control(runner).paused() is True

    silent = Runner({("--help",): help_probe(HELP_17), ("is-paused",): Probe(("dunstctl", "is-paused"), 1, "", "no daemon")})
    assert control(silent).paused() is None


def test_counts_are_absent_on_a_dunstctl_that_has_no_count_and_read_on_one_that_has():
    old = Runner({("--help",): help_probe(HELP_15)})
    assert control(old).counts() == {}

    new = Runner(
        {
            ("--help",): help_probe(HELP_17),
            ("is-paused",): Probe(("dunstctl", "is-paused"), 0, "false\n", ""),
            ("count", "displayed"): Probe(("dunstctl", "count", "displayed"), 0, "2\n", ""),
            ("count", "waiting"): Probe(("dunstctl", "count", "waiting"), 0, "0\n", ""),
            ("count", "history"): Probe(("dunstctl", "count", "history"), 0, "7\n", ""),
        }
    )
    live = control(new).live()
    assert live.counts == {"displayed": 2, "waiting": 0, "history": 7}
    assert "2 displayed" in live.state_line()


def test_a_test_notification_prefers_dunstify_and_says_what_happened():
    runner = Runner(
        {("--help",): help_probe(HELP_15)},
        paths={"dunstctl": "/usr/bin/dunstctl", "dunstify": "/usr/bin/dunstify"},
    )
    assert control(runner).send_test() == "sent with dunstify"
    assert runner.calls[-1][0] == "/usr/bin/dunstify"

    refusing = Runner(
        {("/usr/bin/dunstify", "-u", "normal", "i3paw", DunstControl.TEST_BODY): Probe(("/usr/bin/dunstify",), 1, "", "cannot open display")},
        paths={"dunstctl": "/usr/bin/dunstctl", "dunstify": "/usr/bin/dunstify"},
    )
    assert "dunstify refused: cannot open display" == control(refusing).send_test()

    nothing = Runner({}, paths={"dunstctl": "/usr/bin/dunstctl"})
    assert "neither dunstify nor notify-send" in control(nothing).send_test()


def test_an_action_this_dunstctl_does_not_have_is_named_rather_than_attempted():
    runner = Runner({("--help",): help_probe(HELP_15)})
    assert control(runner).pop_history() == "history-pop done"

    no_history = Runner({("--help",): help_probe(HELP_15.replace("  history-pop                    Pop one notification from history\n", ""))})
    assert control(no_history).pop_history() == "this dunstctl has no history-pop command"
    assert ("history-pop",) not in [call[1:] for call in no_history.calls]


def test_a_missing_dunstctl_is_named_and_no_action_is_attempted():
    runner = Runner({}, paths={})
    live = control(runner).live()
    assert live.running is True
    assert "dunstctl is not installed" in live.note
    assert control(runner).close_all() == live.note
    assert runner.calls == []


# -- the page -------------------------------------------------------------


class StubControl:
    def __init__(self, live: Live, messages: dict[str, str] | None = None) -> None:
        self.state = live
        self.messages = messages or {}
        self.done: list[str] = []

    def live(self) -> Live:
        return self.state

    def send_test(self) -> str:
        self.done.append("test")
        return self.messages.get("test", "sent with dunstify")

    def set_paused(self, paused: bool) -> str:
        self.done.append(f"paused {paused}")
        return self.messages.get("pause", "set-paused done")

    def close_all(self) -> str:
        self.done.append("close")
        return "close-all done"

    def pop_history(self) -> str:
        self.done.append("history")
        return "history-pop done"


def session(tmp_path: Path) -> DunstSession:
    folder = tmp_path / "dunst"
    folder.mkdir(exist_ok=True)
    shutil.copy(FIXTURES / "dunst" / "dunstrc", folder / "dunstrc")
    discovery = Discovery(
        tool="dunst",
        primary=folder / "dunstrc",
        exists=True,
        files=[folder / "dunstrc"],
    )
    return DunstSession(
        discovery,
        Guard(data_root=tmp_path / "data", git=True),
        reload=lambda: None,
        running=lambda: True,
    )


def test_the_page_enables_only_what_this_dunst_offers(tmp_path, qapp):
    stub = StubControl(Live(True, False, ("is-paused", "set-paused", "close-all"), {}, ""))
    page = DunstPage(session(tmp_path), daemon_summary=lambda: "", control=stub)

    assert page.test_button.isEnabled()
    assert page.pause_button.isEnabled()
    assert page.pause_button.text() == "Pause"
    assert page.close_button.isEnabled()
    assert not page.history_button.isEnabled()
    assert "dunst is running, not paused" in page.live_status.text()


def test_a_paused_daemon_reads_resume_and_the_click_says_what_happened(tmp_path, qapp):
    stub = StubControl(
        Live(True, True, ("is-paused", "set-paused"), {"displayed": 1}, ""),
        {"pause": "set-paused done"},
    )
    page = DunstPage(session(tmp_path), daemon_summary=lambda: "", control=stub)

    assert page.pause_button.text() == "Resume"
    page.pause_button.click()
    assert stub.done == ["paused False"]
    assert page.action_note.text() == "set-paused done"


def test_a_page_with_no_daemon_says_so_and_offers_no_buttons(tmp_path, qapp):
    stub = StubControl(Live(False, note="no dunst process is running, so nothing will pick a change up"))
    page = DunstPage(session(tmp_path), daemon_summary=lambda: "", control=stub)

    assert "dunst is not running" in page.live_status.text()
    for button in (page.test_button, page.pause_button, page.close_button, page.history_button):
        assert not button.isEnabled()
