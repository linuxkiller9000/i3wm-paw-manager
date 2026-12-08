"""X resources: the file xrdb reads, kept byte for byte."""

from __future__ import annotations

import pytest

from i3paw.parsers.xresources import parse_xresources

from conftest import fixture_text, variants


@pytest.mark.parametrize("shape", ["lf", "crlf", "no-final-newline", "crlf-no-final-newline"])
def test_every_shape_of_file_comes_back_unchanged(shape):
    text = variants(fixture_text("xresources", "Xresources"))[shape]
    assert parse_xresources(text).render() == text


def test_a_value_changes_on_one_line_and_keeps_its_tab():
    text = fixture_text("xresources", "Xresources")
    document = parse_xresources(text).set("Xft.dpi", "144")
    assert "Xft.dpi:\t144" in document.render()
    assert document.render().splitlines()[0] == text.splitlines()[0]


def test_the_last_definition_of_a_name_is_the_one_that_wins():
    text = "Xft.dpi: 96\nXft.dpi: 192\n"
    document = parse_xresources(text)
    assert document.get("Xft.dpi") == "192"
    assert len(document.find_all("Xft.dpi")) == 2
    assert document.set("Xft.dpi", "144").render() == "Xft.dpi: 96\nXft.dpi: 144\n"


def test_a_name_that_is_not_there_is_added_at_the_end():
    text = "Xft.dpi: 96\n"
    assert parse_xresources(text).set("Xcursor.size", "32").render() == (
        "Xft.dpi: 96\nXcursor.size: 32\n"
    )


def test_a_colour_keeps_its_hash():
    text = "XTerm*background: #181818\n"
    document = parse_xresources(text)
    assert document.get("XTerm*background") == "#181818"
    assert document.set("XTerm*background", "#282828").render() == "XTerm*background: #282828\n"


def test_comments_and_cpp_lines_are_kept_and_reported():
    text = "! a comment\n#include \"other\"\n#define base #181818\nXft.dpi: 96\n"
    document = parse_xresources(text)
    assert document.render() == text
    assert document.directives() == ['#include "other"', "#define base #181818"]
    assert document.names() == ["Xft.dpi"]


def test_a_continued_line_is_kept_and_not_edited():
    text = "Xft.dpi: \\\n  96\nXft.rgba: rgb\n"
    document = parse_xresources(text)
    assert document.render() == text
    assert document.get("Xft.dpi") is None
    assert document.get("Xft.rgba") == "rgb"


def test_an_empty_file_survives():
    for text in ("", "\n", "! nothing here\n"):
        assert parse_xresources(text).render() == text
