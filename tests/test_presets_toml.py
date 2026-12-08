"""The preset reader: a corner of TOML, read strictly and with line numbers."""

from __future__ import annotations

import pytest

from i3paw.presets.toml import TomlError, parse


def test_it_reads_tables_values_and_the_line_each_entry_is_on():
    tables = parse('[preset]\nid = "x"\nversion = 2\nshipped = true\n')
    assert len(tables) == 1
    table = tables[0]
    assert table.name == "preset"
    assert not table.array
    assert table.text("id") == "x"
    assert table.number("version") == 2
    assert table.get("shipped").value is True
    assert table.get("id").line == 2


def test_an_array_of_tables_is_marked_as_one():
    tables = parse('[[set]]\ntool = "i3"\n[[set]]\ntool = "picom"\n')
    assert [table.array for table in tables] == [True, True]
    assert [table.text("tool") for table in tables] == ["i3", "picom"]


def test_a_comment_is_dropped_but_not_a_hash_inside_a_string():
    table = parse('[preset]\nname = "a # b"  # the rest is a comment\n')[0]
    assert table.text("name") == "a # b"


def test_escapes_are_read_and_unknown_ones_are_refused():
    assert parse('[preset]\nname = "a\\"b\\\\c\\nd"\n')[0].text("name") == 'a"b\\c\nd'
    with pytest.raises(TomlError, match="escape"):
        parse('[preset]\nname = "a\\qb"\n')


def test_a_literal_string_keeps_its_backslashes():
    assert parse("[preset]\npath = 'C:\\fonts\\x'\n")[0].text("path") == "C:\\fonts\\x"


@pytest.mark.parametrize(
    "text,message",
    [
        ('id = "x"\n', "before any table"),
        ('[preset]\nid = "x"\nid = "y"\n', "set twice"),
        ('[preset.sub]\nid = "x"\n', "nested tables"),
        ('[preset]\ntags = ["a"]\n', "arrays"),
        ('[preset]\nbox = {a = 1}\n', "inline tables"),
        ('[preset]\nscale = 1.5\n', "decimals"),
        ('[preset]\nname = bare\n', "quote it as a string"),
        ('[preset]\nname = "open\n', "open and close on one line"),
        ('[preset]\nname\n', "expected key = value"),
        ('[preset\n', "opens with"),
    ],
)
def test_what_it_refuses_and_why(text, message):
    with pytest.raises(TomlError) as caught:
        parse(text)
    assert message in str(caught.value)


def test_a_refusal_says_which_line():
    with pytest.raises(TomlError) as caught:
        parse('[preset]\nid = "x"\nscale = 1.5\n')
    assert caught.value.line == 3
    assert "line 3" in str(caught.value)
