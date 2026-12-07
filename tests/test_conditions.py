"""The condition builder's grammar, against picom's own documented examples."""

from __future__ import annotations

import pytest

from i3paw.schema import conditions

DOCUMENTED = [
    "focused",
    "focused = 1",
    "!override_redirect",
    "override_redirect = false",
    "override_redirect != 1",
    'window_type *= "menu"',
    '_NET_WM_WINDOW_TYPE@ *= "MENU"',
    '_NET_WM_STATE@[*] = "_NET_WM_STATE_HIDDEN"',
    '_NET_WM_STATE@[*] *?= "sticky"',
    'name *?= "Firefox"',
    'name %= "*Firefox"',
    'name ~= "Firefox$"',
    "_COMPTON_SHADOW = 0",
    '_NET_FRAME_EXTENTS@[2] < 20 || !_NET_FRAME_EXTENTS@',
    "name = 'Firefox' || name = 'Chromium' && class_i = 'Navigator'",
]


@pytest.mark.parametrize("text", DOCUMENTED)
def test_picoms_own_examples_parse_and_render_back(text):
    node = conditions.parse(text)
    again = conditions.parse(conditions.render(node))
    assert conditions.render(again) == conditions.render(node)
    assert conditions.check(node) == []


def test_and_binds_tighter_than_or():
    node = conditions.parse("name = 'Firefox' || name = 'Chromium' && class_i = 'Navigator'")
    assert isinstance(node, conditions.Junction)
    assert node.op == "||"
    assert isinstance(node.items[1], conditions.Junction)
    assert node.items[1].op == "&&"
    assert (
        conditions.render(node)
        == 'name = "Firefox" || (name = "Chromium" && class_i = "Navigator")'
    )


def test_brackets_keep_their_meaning():
    node = conditions.parse("(name = 'a' || name = 'b') && class_g = 'X'")
    assert node.op == "&&"
    assert node.items[0].op == "||"
    assert conditions.render(node).startswith('(name = "a" || name = "b")')


def test_index_and_client_marker_survive_a_round_trip():
    match = conditions.parse('_NET_WM_STATE@[2] = "_NET_WM_STATE_HIDDEN"')
    assert match.target == "_NET_WM_STATE"
    assert match.client is True
    assert match.index == "2"
    assert conditions.render(match) == '_NET_WM_STATE@[2] = "_NET_WM_STATE_HIDDEN"'


def test_a_number_target_is_written_bare_because_picom_refuses_a_quoted_one():
    assert conditions.render(conditions.Match("width", ">", "10")) == "width > 10"
    assert conditions.render(conditions.Match("width", "!=", '"10"')) == "width != 10"
    problems = conditions.problems_in('width > "ten"')
    assert problems and "whole number" in problems[0]


def test_a_regex_that_does_not_compile_is_reported_not_raised():
    problems = conditions.problems_in('name ~= "[unclosed"')
    assert problems and "will not compile" in problems[0]


def test_a_text_operator_on_a_number_target_is_reported():
    problems = conditions.problems_in('width ~= "10"')
    assert problems and "text operator" in problems[0]


def test_a_number_operator_on_a_text_target_is_reported():
    problems = conditions.problems_in("name > 3")
    assert problems and "number operator" in problems[0]


def test_a_negated_group_says_why_it_cannot_be_built():
    with pytest.raises(conditions.ConditionError) as error:
        conditions.parse("!(name = 'a' && name = 'b')")
    assert "negate the clauses" in str(error.value)


def test_an_unclosed_bracket_is_an_error():
    with pytest.raises(conditions.ConditionError):
        conditions.parse("(name = 'a'")


def test_an_empty_condition_is_an_error():
    with pytest.raises(conditions.ConditionError):
        conditions.parse("   ")
