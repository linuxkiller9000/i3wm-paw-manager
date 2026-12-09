"""The measurement harness: a real session, and a number out of it.

The profile can read settings; only a running compositor can say what those
settings cost. These tests run the harness against a real X server when the
container has one, and say so plainly when it does not, rather than passing on
nothing.
"""

from __future__ import annotations

import pytest

from i3paw.presets import measure


LIGHT = 'backend = "xrender";\nblur-background = false;\nshadow = false;\n'


def test_the_harness_says_what_is_missing_when_it_cannot_run():
    ready, why = measure.available()
    assert isinstance(ready, bool)
    if not ready:
        assert why.startswith("missing "), "a refusal has to name what is missing"


@pytest.mark.skipif(not measure.available()[0], reason="no Xvfb, xdotool or xterm here")
def test_a_session_is_measured_and_reports_what_it_saw():
    result = measure.measure(LIGHT, name="light", seconds=2.0)
    assert result.moves > 0, "the window has to actually move, or nothing was measured"
    assert result.seconds >= 2.0
    assert result.cpu_seconds >= 0
    assert result.compositor.endswith("picom")
    assert result.sentence().startswith("light: ")


@pytest.mark.skipif(not measure.available()[0], reason="no Xvfb, xdotool or xterm here")
def test_a_config_the_compositor_rejects_is_an_error_not_a_zero():
    with pytest.raises(measure.MeasureError):
        measure.measure("this is not a picom config at all\n", name="broken", seconds=0.5)
