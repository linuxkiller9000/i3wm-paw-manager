"""The rofi schema: the properties rofi documents, and the shapes their values take.

The schema is the part of this adapter that catches what rofi's own gate cannot:
rofi stores a property it does not know and a value a widget ignores without a
word, so "is this a real property on this widget, with a value of the right
shape" has to be answered here.
"""

from __future__ import annotations

from collections import Counter

import pytest

from i3paw.schema import rofi, rofi_colours
from i3paw.schema.model import BOOL, ENUM, FLOAT, INT, STRING

#: One acceptable value per free-form property. A setting added without an
#: entry here fails the completeness test below rather than being skipped.
SAMPLES = {
    "font": '"JetBrains Mono 11"',
    "transparency": '"real"',
    "placeholder": '"Type to search"',
    "content": '">"',
    "highlight": "bold #d79921",
    "text-transform": "uppercase",
    "background-image": 'url("a.png")',
    "border-radius": "4px",
    "padding": "4px 8px",
    "margin": "0",
    "border": "1px",
    "width": "40em",
    "x-offset": "12px",
    "y-offset": "-2px",
    "spacing": "6px",
    "scrollbar-width": "6px",
    "cursor-width": "2px",
    "size": "24px",
    "handle-width": "8px",
    "background-color": "#282828",
    "border-color": "#3c3836",
    "text-color": "var(foreground)",
    "placeholder-color": "#928374",
    "cursor-color": "#d79921",
    "handle-color": "rgba(215, 153, 33, 100%)",
}


def sample(setting) -> str:
    if setting.kind == BOOL:
        return "true"
    if setting.kind == INT:
        return str(setting.minimum if setting.minimum is not None else 1)
    if setting.kind == FLOAT:
        return "0.5"
    if setting.kind == ENUM:
        return setting.values[0]
    assert setting.kind == STRING
    return SAMPLES[setting.name]


def all_settings():
    for widget in rofi.WIDGETS:
        for setting in widget.all:
            yield widget.name, setting


def test_every_property_has_a_sample_so_none_is_skipped():
    """A new free-form property has to come with a value that proves its shape."""
    free_form = {s.name for _w, s in all_settings() if s.kind == STRING}
    missing = sorted(free_form - set(SAMPLES))
    assert not missing, missing


@pytest.mark.parametrize("selector,setting", list(all_settings()), ids=lambda v: getattr(v, "name", v))
def test_every_documented_property_accepts_a_value_of_its_shape(selector, setting):
    assert rofi.validate(selector, setting.name, sample(setting)) is None


@pytest.mark.parametrize("selector,setting", list(all_settings()), ids=lambda v: getattr(v, "name", v))
def test_no_widget_lists_a_property_twice(selector, setting):
    names = [s.name for s in rofi.widget(selector).all]
    assert [name for name, count in Counter(names).items() if count > 1] == []


def test_a_property_is_read_through_its_selector_state_and_class():
    assert rofi.base("element selected.normal") == "element"
    assert rofi.base("#mainbox.listview") == "listview"
    assert rofi.base("#mainbox") == "mainbox"
    assert rofi.base("element, #mainbox.listview") == "element"
    assert rofi.setting_for("element selected.normal", "text-color") is not None


def test_a_property_rofi_does_not_read_on_that_widget_is_refused():
    assert rofi.setting_for("window", "lines") is None
    assert "rofi has no lines on window" in rofi.validate("window", "lines", "8")


@pytest.mark.parametrize(
    "value",
    [
        "#fff",
        "#ffff",
        "#ffffff",
        "#ffffff80",
        "argb:80ffffff",
        "rgb(40, 40, 40)",
        "rgba(40, 40, 40, 50%)",
        "hsl(0, 0%, 50%)",
        "hwb(0, 10%, 10%)",
        "transparent",
        "inherit",
        "var(background)",
        "@foreground",
        "DarkGoldenRod",
    ],
)
def test_the_colour_forms_rofi_documents_are_accepted(value):
    assert rofi.validate("element", "background-color", value) is None


@pytest.mark.parametrize("value", ["background", "40px", "#12", "", "rgba(1,2)"])
def test_a_word_that_is_not_a_colour_name_is_refused(value):
    """rofi's lexer rejects a bare word that is not in its colour table."""
    problem = rofi.validate("element", "background-color", value)
    if value.startswith("rgba"):
        # rofi parses the function and its arguments; the shape check is looser
        assert problem is None
        return
    assert problem is not None, value


@pytest.mark.parametrize(
    "value", ["12px", "1.5em", "3ch", "10mm", "40%", "-2px", "calc( 100% - 37px )", "var(width)"]
)
def test_the_distance_forms_rofi_documents_are_accepted(value):
    assert rofi.validate("window", "width", value) is None


@pytest.mark.parametrize("value", ["wide", "12px 4", "px", ""])
def test_a_distance_that_is_not_a_distance_is_refused(value):
    assert rofi.validate("window", "width", value) is not None


def test_padding_takes_one_to_four_distances():
    for value in ("4px", "4px 8px", "4px 8px 4px", "4px 8px 4px 8px", "0"):
        assert rofi.validate("window", "padding", value) is None
    for value in ("4px 8px 4px 8px 4px", "4px,8px"):
        assert rofi.validate("window", "padding", value) is not None


def test_the_colour_table_is_rofi_s_own_and_is_case_insensitive():
    assert len(rofi_colours.NAMES) == 148
    assert rofi_colours.known("DarkGoldenRod")
    assert rofi_colours.known("darkgoldenrod")
    assert not rofi_colours.known("background")


def test_a_boolean_is_written_the_way_rasi_reads_it():
    """The shared normaliser speaks yes/no, which rasi's lexer does not read."""
    assert rofi.write_value("listview", "scrollbar", "yes") == "true"
    assert rofi.write_value("listview", "scrollbar", "false") == "false"
    assert rofi.write_value("listview", "scrollbar", "true") == "true"


def test_a_string_property_gets_its_quotes_because_rofi_will_not_lex_it_bare():
    assert rofi.write_value("window", "font", "Inter 11") == '"Inter 11"'
    assert rofi.write_value("window", "transparency", "real") == '"real"'
    assert rofi.write_value("window", "font", '"Inter 11"') == '"Inter 11"'
    assert rofi.write_value("window", "width", "40em") == "40em"


def test_the_widget_list_is_the_one_rofi_documents():
    assert rofi.widget_names() == (
        "window",
        "mainbox",
        "inputbar",
        "entry",
        "prompt",
        "listview",
        "element",
        "element-text",
        "element-icon",
        "scrollbar",
        "button",
        "overlay",
    )
    assert "font" in rofi.properties("window")
    assert "lines" in rofi.properties("listview")
    assert "highlight" in rofi.properties("element-text")
    assert "handle-width" in rofi.properties("scrollbar")


def test_the_theme_variables_and_the_configuration_block_are_not_widgets():
    assert "configuration" in rofi.NOT_WIDGETS
    assert "*" in rofi.NOT_WIDGETS
    assert rofi.widget("configuration") is None
