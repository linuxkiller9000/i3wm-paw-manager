"""The lightweight profile: a claim about the machine that can be checked.

"Lightweight" is not a colour scheme, so it has to name the settings that make
it true and say which one breaks it when it does not hold. These tests hold the
checks to that: a config that keeps the promise passes, and one that turns blur
or a fade back on fails by naming the line.
"""

from __future__ import annotations

from i3paw.presets import lightweight as profile


def light() -> dict:
    return {
        profile.address("picom", "backend", "backend"): "xrender",
        profile.address("picom", "blur-background", "blur-background"): "false",
        profile.address("picom", "shadows", "shadows"): "false",
        profile.address("picom", "opacity", "inactive-opacity"): "1",
        profile.address("picom", "fading", "fading"): "false",
        profile.address("picom", "vsync", "vsync"): "false",
    }


def test_a_light_config_holds_the_profile():
    assert profile.verify(light()) == []
    assert profile.holds(light())


def test_a_missing_setting_is_not_a_failure():
    assert profile.holds({}), "the profile has an opinion only about keys it names"


def test_blur_turned_back_on_fails_and_names_the_line():
    settings = light()
    settings[profile.address("picom", "blur-background", "blur-background")] = "true"
    findings = profile.verify(settings)
    assert len(findings) == 1
    assert "picom [blur-background] blur-background" in findings[0].sentence()
    assert "blur is off" in findings[0].sentence()


def test_a_see_through_window_fails_and_says_what_it_read():
    settings = light()
    settings[profile.address("picom", "opacity", "inactive-opacity")] = "0.9"
    findings = profile.verify(settings)
    assert [finding.where for finding in findings] == [
        profile.address("picom", "opacity", "inactive-opacity")
    ]
    assert "0.9" in findings[0].sentence()


def test_the_wrong_backend_fails():
    settings = light()
    settings[profile.address("picom", "backend", "backend")] = "glx"
    assert "xrender" in profile.verify(settings)[0].sentence()


def test_the_profile_reads_as_one_sentence():
    text = profile.statement()
    assert text.startswith("the compositor draws in software")
    assert text.endswith("the compositor does not wait on vsync")
    assert " and " in text
