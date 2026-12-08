"""The font gate: fc-match never fails, so the check is the comparison.

One of these tests runs the real fc-match on the machine, because the whole rule
rests on what it actually answers.
"""

from __future__ import annotations

import subprocess

from i3paw.config import fonts


class Fake:
    def __init__(self, stdout: str = "", stderr: str = "", returncode: int = 0) -> None:
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


def test_a_family_that_is_installed_is_installed():
    status = fonts.check("DejaVu Sans")
    assert status.installed, status.reason
    assert "DejaVu Sans" in status.note


def test_a_family_that_is_not_installed_is_caught_by_the_comparison():
    status = fonts.check("Definitely Not A Real Font Name")
    assert not status.installed
    assert "resolved it to" in status.reason
    assert "not installed" in status.note


def test_a_generic_family_is_always_acceptable():
    status = fonts.check("monospace")
    assert status.installed
    assert "generic" in status.reason


def test_a_family_resolved_to_something_else_is_missing():
    def runner(*_args, **_kwargs):
        return Fake(stdout="DejaVu Sans|/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf\n")

    status = fonts.check("Inter", binary="/usr/bin/fc-match", runner=runner)
    assert not status.installed
    assert status.resolved == "DejaVu Sans"
    assert "DejaVu Sans" in status.reason


def test_the_first_family_of_a_pattern_is_what_is_compared():
    def runner(*_args, **_kwargs):
        return Fake(stdout="JetBrains Mono,JetBrains Mono NL|/fonts/JBM.ttf\n")

    assert fonts.check("JetBrains Mono", binary="fc-match", runner=runner).installed
    assert not fonts.check("Inter", binary="fc-match", runner=runner).installed


def test_without_fc_match_a_family_cannot_be_checked_and_is_not_written():
    status = fonts.check("Inter", binary=None)
    if fonts.fc_match_binary() is None:
        assert not status.installed
        assert "fc-match is not installed" in status.reason
    assert status.family == "Inter"


def test_a_missing_fc_match_says_so():
    status = fonts.check("Inter", binary="")
    assert not status.installed
    assert "cannot be checked" in status.reason


def test_a_failing_fc_match_is_not_treated_as_installed():
    def runner(*_args, **_kwargs):
        return Fake(returncode=2, stderr="boom")

    status = fonts.check("Inter", binary="fc-match", runner=runner)
    assert not status.installed
    assert "boom" in status.reason


def test_fc_match_that_cannot_run_is_not_treated_as_installed():
    def runner(*_args, **_kwargs):
        raise OSError("no such file")

    status = fonts.check("Inter", binary="fc-match", runner=runner)
    assert not status.installed
    assert "could not be run" in status.reason


def test_an_empty_family_is_refused():
    assert not fonts.check("").installed
    assert not fonts.check("   ").installed


def test_may_write_carries_the_sentence_for_the_page():
    ok, sentence = fonts.may_write(fonts.FontStatus("Inter", True))
    assert ok and sentence == ""
    ok, sentence = fonts.may_write(
        fonts.FontStatus("Inter", False, resolved="DejaVu Sans", reason="fc-match resolved it to DejaVu Sans")
    )
    assert not ok
    assert "Inter was left alone" in sentence


def test_check_many_covers_each_family_once():
    found = fonts.check_many(["monospace", "", "monospace"])
    assert list(found) == ["monospace"]


def test_the_real_fc_match_answers_the_way_the_plan_says_it_does():
    """The plan's claim, checked against the binary on this machine."""
    binary = fonts.fc_match_binary()
    if binary is None:
        return
    out = subprocess.run(
        [binary, "-f", "%{family}|%{file}\n", "Definitely Not A Real Font Name"],
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0
    assert out.stdout.strip()
    assert "Definitely Not A Real Font Name" not in out.stdout
