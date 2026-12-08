"""The rasi parser: the fourth dialect, held to the same contract as the rest.

Every other config in this app is INI or libconfig. rasi is neither: sections
are braces, comments are C style and nest, values carry units and functions, and
a property name is rewritten by the lexer. So the gate is the same as for the
other three (parse, render, compare) and the cases are the ones rasi adds.
"""

from __future__ import annotations

import difflib

import pytest

from i3paw import parsers
from i3paw.parsers import rasi

from conftest import FIXTURES, variants

FILES = ("config.rasi", "themes/gruvbox-dark-faded.rasi", "kitchen-sink.rasi")


def text_of(name: str) -> str:
    return (FIXTURES / "rofi" / name).read_text(encoding="utf-8")


def _cases():
    for name in FILES:
        for label, body in variants(text_of(name)).items():
            yield pytest.param(body, id=f"{name}-{label}")


@pytest.mark.parametrize("text", list(_cases()))
def test_render_is_byte_identical(text: str) -> None:
    assert rasi.parse(text).render() == text


@pytest.mark.parametrize("name", FILES)
def test_the_shared_registry_parses_rofi(name: str) -> None:
    text = text_of(name)
    assert parsers.parse("rofi", text).render() == text


@pytest.mark.parametrize("name", FILES)
def test_one_edit_changes_exactly_one_line(name: str) -> None:
    text = text_of(name)
    doc = rasi.parse(text)
    entry = doc.entries()[0]
    edited = doc.set_value(entry, "EDITED-VALUE").render()
    diff = [
        line
        for line in difflib.unified_diff(
            text.splitlines(), edited.splitlines(), lineterm="", n=0
        )
        if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
    ]
    assert len(diff) == 2, diff


def test_an_unknown_property_and_an_unknown_section_survive() -> None:
    text = (
        "window {\n"
        "    some-future-property: 3px;\n"
        "}\n"
        "\n"
        "some-future-widget {\n"
        "    width: 10px;\n"
        "}\n"
    )
    doc = rasi.parse(text)
    assert doc.render() == text
    assert ("some-future-widget", "width") in [
        (entry.section, entry.key) for entry in doc.entries()
    ]


def test_a_nested_block_comment_is_one_comment() -> None:
    text = "/* outer /* inner */ still the comment */\nwindow { width: 1px; }\n"
    doc = rasi.parse(text)
    assert doc.render() == text
    assert [entry.key for entry in doc.entries()] == ["width"]


def test_a_line_comment_inside_a_string_is_not_a_comment() -> None:
    text = 'window {\n    background-image: url("http://example.invalid/a//b.png");\n}\n'
    doc = rasi.parse(text)
    assert doc.render() == text
    assert doc.entries()[0].value == 'url("http://example.invalid/a//b.png")'


def test_a_missing_semicolon_keeps_the_bytes_and_is_marked_unterminated() -> None:
    text = "window {\n    width: 40%\n}\n"
    doc = rasi.parse(text)
    assert doc.render() == text
    node = doc.entries()[0].node
    assert isinstance(node, rasi.Declaration)
    assert node.terminated is False


def test_the_lexer_alias_color_is_reported_as_text_color() -> None:
    """rofi's lexer rewrites `color` to `text-color` inside a section."""
    doc = rasi.parse("element-text {\n    color: #fff;\n}\n")
    assert doc.entries()[0].key == "text-color"
    assert doc.entries()[0].node.name == "color"


def test_statements_keep_their_form_and_read_their_target() -> None:
    text = '@import "a.rasi"\n?import "b.rasi"\n@theme "c"\n'
    doc = rasi.parse(text)
    assert doc.render() == text
    assert [(s.head, s.name, s.optional) for s in doc.imports()] == [
        ("@import", "a.rasi", False),
        ("?import", "b.rasi", True),
        ("@theme", "c", False),
    ]


def test_a_theme_statement_is_the_last_reset() -> None:
    doc = rasi.parse('@theme "a"\nwindow { width: 1px; }\n@theme "b"\nwindow { width: 2px; }\n')
    index = doc.last_theme_index()
    assert index is not None
    assert doc.nodes[index].name == "b"
    assert doc.nodes[index].kind == "theme"


def test_a_media_block_is_a_section_holding_sections() -> None:
    text = "@media ( min-width: 1200px ) {\n    window {\n        width: 720px;\n    }\n}\n"
    doc = rasi.parse(text)
    assert doc.render() == text
    assert doc.section_names() == ["@media ( min-width: 1200px )"]


def test_a_state_selector_keeps_its_whole_name() -> None:
    doc = rasi.parse("element selected.normal {\n    background-color: #fff;\n}\n")
    assert doc.section_names() == ["element selected.normal"]


def test_a_comma_separated_selector_keeps_its_whole_name() -> None:
    doc = rasi.parse("element, #mainbox.listview {\n    cursor: pointer;\n}\n")
    assert doc.section_names() == ["element, #mainbox.listview"]


def test_a_property_set_twice_is_reported() -> None:
    doc = rasi.parse("window {\n    width: 1px;\n    width: 2px;\n}\n")
    assert doc.duplicate_properties() == [("window", "width")]


def test_entries_carry_a_dotted_path() -> None:
    doc = rasi.parse("window {\n    width: 40em;\n}\n")
    assert doc.entries()[0].path == "window.width"
    assert doc.get("width", "window") == "40em"


# -- adding a property ------------------------------------------------------


def test_a_property_is_appended_inside_the_section_that_exists() -> None:
    text = "window {\n    width: 1px;\n}\n"
    nodes = rasi.add_declaration(rasi.parse(text).nodes, "window", "border", "2px")
    assert rasi.RasiDocument(text, nodes).render() == (
        "window {\n    width: 1px;\n    border: 2px;\n}\n"
    )


def test_a_missing_section_is_added_after_the_theme() -> None:
    """Everything above @theme is discarded by rofi, so a new block goes below it."""
    text = 'configuration {\n    modi: "drun";\n}\n\n@theme "x"\n\nwindow {\n    width: 1px;\n}\n'
    nodes = rasi.add_declaration(rasi.parse(text).nodes, "listview", "lines", "8")
    rendered = rasi.RasiDocument(text, nodes).render()
    assert rendered.index("listview") > rendered.index("@theme")
    assert "listview {\n    lines: 8;\n}\n" in rendered


def test_a_section_that_only_exists_above_the_theme_is_written_again_below_it() -> None:
    text = '@theme "x"\nwindow {\n    width: 1px;\n}\n'
    # a window block above the theme would be dead text, so a second one is made
    above = "window {\n    width: 9px;\n}\n" + text
    nodes = rasi.add_declaration(rasi.parse(above).nodes, "window", "border", "2px")
    rendered = rasi.RasiDocument(above, nodes).render()
    assert rendered.count("window {") == 2
    assert rendered.rindex("window {") > rendered.index("@theme")


def test_a_new_file_section_keeps_a_crlf_line_ending() -> None:
    text = 'window {\r\n    width: 1px;\r\n}\r\n'
    nodes = rasi.add_declaration(rasi.parse(text).nodes, "listview", "lines", "8")
    rendered = rasi.RasiDocument(text, nodes).render()
    assert "\r\n" in rendered
    assert "listview {\r\n    lines: 8;\r\n}" in rendered
