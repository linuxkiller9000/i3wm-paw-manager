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
        profile.address("picom", "options", "backend"): "xrender",
        profile.address("picom", "options", "blur-background"): "false",
        profile.address("picom", "options", "shadow"): "false",
        profile.address("picom", "options", "inactive-opacity"): "1",
        profile.address("picom", "options", "fading"): "false",
    }


def test_a_light_config_holds_the_profile():
    assert profile.verify(light()) == []
    assert profile.holds(light())


def test_a_missing_setting_is_not_a_failure():
    assert profile.holds({}), "the profile has an opinion only about keys it names"


def test_blur_turned_back_on_fails_and_names_the_line():
    settings = light()
    settings[profile.address("picom", "options", "blur-background")] = "true"
    findings = profile.verify(settings)
    assert len(findings) == 1
    assert "picom [options] blur-background" in findings[0].sentence()
    assert "blur is off" in findings[0].sentence()


def test_a_see_through_window_fails_and_says_what_it_read():
    settings = light()
    settings[profile.address("picom", "options", "inactive-opacity")] = "0.9"
    findings = profile.verify(settings)
    assert [finding.where for finding in findings] == [
        profile.address("picom", "options", "inactive-opacity")
    ]
    assert "0.9" in findings[0].sentence()


def test_the_wrong_backend_fails():
    settings = light()
    settings[profile.address("picom", "options", "backend")] = "glx"
    assert "xrender" in profile.verify(settings)[0].sentence()


def test_the_profile_reads_as_one_sentence():
    text = profile.statement()
    assert text.startswith("the compositor draws in software")
    assert text.endswith("windows do not fade")
    assert " and " in text


# -- the shipped look is held to the profile ------------------------------------
#
# A look called Lightweight that fails its own profile is a look that lies about
# what it does, so the shipped one is checked rather than trusted.


def shipped():
    from pathlib import Path

    from i3paw.presets import document

    path = Path(document.__file__).with_name("looks") / "lightweight.toml"
    return document.load(path, shipped=True)


def test_the_shipped_lightweight_look_holds_its_own_profile():
    settings = profile.settings_of(shipped())
    assert settings, "the look has to set something for this to mean anything"
    findings = profile.verify(settings)
    assert findings == [], " | ".join(finding.sentence() for finding in findings)


def test_the_look_names_the_settings_the_profile_cares_about():
    settings = profile.settings_of(shipped())
    assert profile.address("picom", "options", "shadow") in settings
    assert profile.address("picom", "options", "blur-background") in settings
    assert profile.address("picom", "options", "inactive-opacity") in settings


def test_the_measured_numbers_sit_where_the_budget_says_they_do():
    ok, sentence = profile.within_budget(profile.MEASURED_LIGHT_CPU_PER_1000_MOVES, 1000)
    assert ok, sentence
    ok, sentence = profile.within_budget(profile.MEASURED_HEAVY_CPU_PER_1000_MOVES, 1000)
    assert ok, sentence
    ok, sentence = profile.within_budget(profile.BUDGET_CPU_PER_1000_MOVES * 2, 1000)
    assert not ok and "over" in sentence
