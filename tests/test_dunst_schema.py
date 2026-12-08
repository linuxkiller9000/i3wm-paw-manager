"""The dunst table: what dunst reads, and where the manual and the source disagree.

The table is generated from dunst's own ``src/settings_data.h``, which is the
list dunst checks a config against. The tests here are about the places where
reading the manual instead would have produced a wrong page: the keys the manual
documents under the global section that dunst only accepts inside a rule, the
urgency sections' six keys, and the value shapes that a name does not tell you.
"""

from __future__ import annotations

import pytest

from i3paw.schema import dunst
from i3paw.schema.model import (
    BOOL,
    COLOR,
    ENUM,
    GRADIENT,
    LENGTH,
    STRING,
    TIME,
    validate,
)


def test_the_table_is_the_size_dunst_s_table_is():
    assert len(dunst.GLOBAL) == 65
    assert len(dunst.URGENCY) == 6
    assert len(dunst.EXPERIMENTAL) == 3
    # 9 filters and 30 keys that change the notification, from struct rule. Three
    # of the 30 (format, min_icon_size, max_icon_size) are listed under the
    # global section in the table and carry a rule offset as well, so a count of
    # the entries whose section is a rule comes up three short.
    assert len(dunst.RULES) == 39


def test_every_setting_has_a_kind_the_editors_know():
    known = {BOOL, COLOR, ENUM, GRADIENT, LENGTH, STRING, TIME, "int", "float", "path"}
    for setting in dunst.ALL + dunst.URGENCY + dunst.RULES:
        assert setting.kind in known, (setting.name, setting.kind)


@pytest.mark.parametrize(
    "key",
    ["markup", "alignment", "icon_position", "word_wrap", "progress_bar_horizontal_alignment"],
)
def test_a_key_the_manual_calls_global_but_dunst_reads_in_a_rule_is_not_offered_globally(key):
    """These are documented under the global section and rejected there.

    dunst matches a setting's section exactly unless the section is a rule, and
    these entries are rule-only in its own table. Offering them on the global
    page would write a line dunst refuses to read.
    """
    assert dunst.BY_KEY.get(key) is None
    assert key in {setting.name for setting in dunst.RULES}


def test_an_urgency_section_takes_six_keys_and_no_more():
    assert dunst.urgency_keys() == (
        "icon",
        "background",
        "foreground",
        "highlight",
        "frame_color",
        "timeout",
    )
    assert dunst.option("urgency_normal", "background") is not None
    assert dunst.option("urgency_normal", "width") is None, "an urgency cannot set the width"


def test_a_key_is_found_in_any_of_the_three_urgency_sections():
    for section in dunst.URGENCY_SECTIONS:
        assert dunst.option(section, "timeout") is not None
    assert dunst.section("urgency_normal").settings is dunst.URGENCY


def test_the_value_shapes_that_the_names_do_not_tell_you():
    assert dunst.BY_KEY["offset"].kind == LENGTH
    assert dunst.BY_KEY["width"].kind == LENGTH
    assert dunst.BY_KEY["height"].kind == LENGTH
    assert dunst.BY_KEY["font"].kind == STRING
    assert dunst.BY_KEY["format"].kind == STRING
    assert "%s" in dunst.BY_KEY["format"].note and "%b" in dunst.BY_KEY["format"].note
    assert dunst.BY_KEY["follow"].values == ("mouse", "keyboard", "none")
    assert dunst.BY_KEY["sort"].values == (
        "true",
        "false",
        "id",
        "urgency_ascending",
        "urgency_descending",
        "update",
    )
    assert dunst.option("urgency_low", "timeout").kind == TIME
    assert dunst.option("urgency_low", "background").kind == COLOR
    assert dunst.option("urgency_low", "highlight").kind == GRADIENT


def test_a_length_is_a_number_or_a_pair_and_offset_still_takes_the_old_form():
    offset = dunst.BY_KEY["offset"]
    assert validate(offset, "(10, 50)") is None
    assert validate(offset, "10x50") is None, "dunst still reads the old NxN form"
    # a bare number is read as both parts: dunst takes 10 to mean (10, 10)
    assert validate(offset, "10") is None
    width = dunst.BY_KEY["width"]
    assert validate(width, "300") is None
    assert validate(width, "(0, 300)") is None
    assert validate(width, "wide") is not None


def test_a_time_is_whole_seconds_and_minus_one_is_the_floor():
    timeout = dunst.option("urgency_low", "timeout")
    assert validate(timeout, "10") is None
    assert validate(timeout, "0") is None
    assert validate(timeout, "-1") is None
    assert validate(timeout, "-2") is not None
    assert validate(timeout, "10s") is not None


def test_a_gradient_is_one_colour_or_two_and_a_word_is_neither():
    highlight = dunst.option("urgency_low", "highlight")
    assert validate(highlight, "#7f7fff") is None
    assert validate(highlight, "#000000 40% #ffffff") is None
    assert validate(highlight, "blue") is not None


def test_a_value_outside_a_value_list_is_refused_by_name():
    follow = dunst.BY_KEY["follow"]
    assert validate(follow, "sideways") == "follow: expected one of mouse, keyboard, none"


def test_the_keys_a_config_may_still_carry_are_named_as_removed_not_as_typos():
    assert "split into width" in dunst.removed("geometry")
    assert "rule" in dunst.removed("markup")
    assert dunst.removed("not_a_key_at_all") is None
