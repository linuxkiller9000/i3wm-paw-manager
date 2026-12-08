"""The TOML writer: byte-faithful, one line per edit, inline tables intact.

alacritty's config is the only TOML this app writes, and a config file is a
thing people read, so the parser has to give back exactly what it was given and
change only the value it was asked to change.
"""

from __future__ import annotations

import pytest

from i3paw.parsers.toml import decode, inline_members, parse_toml, quote, split_dotted

from conftest import fixture_path, fixture_text, variants


@pytest.mark.parametrize("shape", ["lf", "crlf", "no-final-newline", "crlf-no-final-newline"])
def test_every_shape_of_file_comes_back_unchanged(shape):
    text = variants(fixture_text("alacritty", "alacritty.toml"))[shape]
    assert parse_toml(text).render() == text


@pytest.mark.parametrize("shape", ["lf", "crlf", "no-final-newline", "crlf-no-final-newline"])
def test_the_imported_theme_comes_back_unchanged(shape):
    text = variants(fixture_text("alacritty", "gruvbox.toml"))[shape]
    assert parse_toml(text).render() == text


def test_an_empty_file_and_a_file_of_comments_survive():
    for text in ("", "\n", "# only a comment\n", "[colors.primary]\n"):
        assert parse_toml(text).render() == text


def test_an_existing_value_changes_on_one_line():
    text = fixture_text("alacritty", "alacritty.toml")
    document = parse_toml(text).set(("colors", "normal"), "red", '"#ff0000"')
    before = text.splitlines()
    after = document.render().splitlines()
    assert len(before) == len(after)
    changed = [line for line, other in zip(before, after) if line != other]
    assert changed == ['red = "#cc241d"']


def test_a_key_already_in_the_file_keeps_its_spacing_and_comment():
    text = '[window]\nopacity   =   0.9   # see the compositor\n'
    document = parse_toml(text).set(("window",), "opacity", "0.8")
    assert document.render() == '[window]\nopacity   =   0.8   # see the compositor\n'


def test_a_new_key_goes_inside_its_own_table_not_at_the_end_of_the_file():
    text = '[colors.primary]\nbackground = "#000000"\n\n[font]\nsize = 11.0\n'
    document = parse_toml(text).set(("colors", "primary"), "foreground", '"#ffffff"')
    assert document.render() == (
        '[colors.primary]\nbackground = "#000000"\nforeground = "#ffffff"\n\n[font]\nsize = 11.0\n'
    )


def test_a_new_table_is_added_at_the_end_with_a_blank_line_before_it():
    text = "[font]\nsize = 11.0\n"
    document = parse_toml(text).set(("colors", "normal"), "red", '"#ff0000"')
    assert document.render() == '[font]\nsize = 11.0\n\n[colors.normal]\nred = "#ff0000"\n'


def test_a_file_with_no_final_newline_gains_one_before_a_new_table():
    text = "[font]\nsize = 11.0"
    document = parse_toml(text).set(("window",), "opacity", "0.9")
    assert document.render() == "[font]\nsize = 11.0\n\n[window]\nopacity = 0.9\n"


def test_an_inline_table_is_edited_member_by_member():
    text = "[window]\npadding = { x = 12, y = 12 }\n"
    document = parse_toml(text).set_member(("window",), "padding", "x", "16")
    assert document.render() == "[window]\npadding = { x = 16, y = 12 }\n"


def test_a_member_missing_from_an_inline_table_is_added():
    text = "[window]\npadding = { x = 12 }\n"
    document = parse_toml(text).set_member(("window",), "padding", "y", "6")
    assert document.render() == "[window]\npadding = { x = 12, y = 6 }\n"


def test_an_inline_table_that_is_not_there_is_created():
    text = "[window]\nopacity = 0.9\n"
    document = parse_toml(text).set_member(("window",), "padding", "x", "8")
    assert "padding = { x = 8 }" in document.render()


def test_the_members_of_an_inline_table_can_be_read():
    members = inline_members("{ x = 12, y = 12 }")
    assert [(name, decode(value)) for _lead, name, _sep, value, _trail in members] == [
        ("x", "12"),
        ("y", "12"),
    ]


def test_a_hash_inside_a_string_is_not_a_comment():
    text = '[colors.primary]\nbackground = "#1e1e2e"  # base\n'
    document = parse_toml(text)
    assert document.get(("colors", "primary"), "background") == "#1e1e2e"
    assert document.render() == text


def test_a_value_over_several_lines_is_kept_and_left_alone():
    text = '[colors]\nindexed_colors = [\n  { index = 16, color = "#000000" },\n]\n'
    document = parse_toml(text)
    assert document.render() == text
    assert document.entries() == []
    changed = document.set(("colors",), "transparent_background_colors", "true")
    assert 'indexed_colors = [\n  { index = 16, color = "#000000" },\n]' in changed.render()


def test_an_array_of_tables_is_never_written_into():
    text = '[[colors.indexed_colors]]\nindex = 16\ncolor = "#000000"\n'
    document = parse_toml(text)
    assert document.render() == text
    assert [entry.key for entry in document.entries()] == ["index", "color"]


def test_a_duplicate_key_is_replaced_where_it_last_appears():
    text = "[font]\nsize = 11.0\nsize = 12.0\n"
    document = parse_toml(text).set(("font",), "size", "13.0")
    assert document.render() == "[font]\nsize = 11.0\nsize = 13.0\n"


def test_a_dotted_name_splits_on_dots_but_not_inside_quotes():
    assert split_dotted("colors.primary") == ("colors", "primary")
    assert split_dotted('"a.b".c') == ("a.b", "c")


def test_quoting_a_value_escapes_what_toml_needs():
    assert quote('a "quoted" name') == '"a \\"quoted\\" name"'
    assert decode(quote('a "quoted" name')) == 'a "quoted" name'


def test_the_parser_is_the_one_the_package_exposes():
    from i3paw import parsers

    assert parsers.parse("alacritty", "[font]\nsize = 11.0\n").render() == "[font]\nsize = 11.0\n"


def test_the_imported_theme_is_the_file_the_values_come_from():
    """The fixture pair is the shape a theme import makes on disk."""
    primary = parse_toml(fixture_text("alacritty", "alacritty.toml"))
    theme = parse_toml(fixture_text("alacritty", "gruvbox.toml"))
    assert primary.get(("general",), "import") == '["gruvbox.toml"]'
    assert theme.get(("colors", "normal"), "red") == "#cc241d"
    assert fixture_path("alacritty", "gruvbox.toml").is_file()
