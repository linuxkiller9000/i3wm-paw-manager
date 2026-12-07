"""The gate: every parser must give back the file it was handed, byte for byte.

If a parser drops a comment, reorders a section, normalises spacing, loses an
unknown key or rewrites a line ending, these tests fail. A single edit must
produce a one-line diff and touch nothing else.
"""

from __future__ import annotations

import difflib

import pytest

from conftest import MAIN, fixture_text, variants
from i3paw import parsers

TOOLS = list(MAIN)


def _variant_cases():
    for tool in TOOLS:
        text = fixture_text(tool)
        for name, content in variants(text).items():
            yield pytest.param(tool, content, id=f"{tool}-{name}")


@pytest.mark.parametrize("tool,text", list(_variant_cases()))
def test_render_is_byte_identical(tool: str, text: str) -> None:
    doc = parsers.parse(tool, text)
    assert doc.render() == text


@pytest.mark.parametrize("tool", TOOLS)
def test_unknown_keys_and_directives_survive(tool: str) -> None:
    text = fixture_text(tool)
    unknown = {
        "i3": "some_future_directive 42\n",
        "picom": "some-future-option = true;\n",
        "polybar": "some-future-key = 1\n",
        "dunst": "    some_future_setting = 1\n",
    }[tool]
    if tool == "i3":
        patched = text + unknown
    elif tool == "dunst":
        patched = text.replace("[global]\n", "[global]\n" + unknown, 1)
    else:
        patched = unknown + text
    doc = parsers.parse(tool, patched)
    assert doc.render() == patched
    assert unknown.strip() in doc.render()


@pytest.mark.parametrize("tool", TOOLS)
def test_single_edit_touches_exactly_one_line(tool: str) -> None:
    text = fixture_text(tool)
    doc = parsers.parse(tool, text)
    entry = doc.entries()[0]
    edited = doc.set_value(entry, "EDITED-VALUE")
    before = text.splitlines()
    after = edited.render().splitlines()
    ops = [
        op
        for op in difflib.SequenceMatcher(a=before, b=after).get_opcodes()
        if op[0] != "equal"
    ]
    assert len(ops) == 1, ops
    tag, i1, i2, j1, j2 = ops[0]
    assert tag == "replace"
    assert i2 - i1 == 1 and j2 - j1 == 1
    assert "EDITED-VALUE" in after[j1]
    assert edited.render().count("EDITED-VALUE") == 1


@pytest.mark.parametrize("tool", TOOLS)
def test_edited_document_reparses_to_the_same_text(tool: str) -> None:
    text = fixture_text(tool)
    doc = parsers.parse(tool, text)
    entry = doc.entries()[0]
    edited = doc.set_value(entry, "second-value")
    again = parsers.parse(tool, edited.render())
    assert again.render() == edited.render()
    assert again.get(entry.key, entry.section) == "second-value"


# -- the specific traps ---------------------------------------------------


def test_i3_exec_line_is_not_read_as_a_directive() -> None:
    doc = parsers.i3.parse(fixture_text("i3"))
    gaps = doc.find("gaps")
    assert all("99" not in e.value for e in gaps)
    assert any("inner 99" in e.value for e in doc.find("exec"))


def test_i3_hash_inside_quotes_is_not_a_comment() -> None:
    doc = parsers.i3.parse(fixture_text("i3"))
    binding = [e for e in doc.bindings() if "echo" in e.value][0]
    assert binding.value.endswith("""echo "#"'""")


def test_i3_duplicate_directive_keeps_both_and_edits_only_the_first() -> None:
    doc = parsers.i3.parse(fixture_text("i3"))
    inner = doc.find("gaps")
    inner = [e for e in inner if e.value.startswith("inner")]
    assert [e.value for e in inner] == ["inner 10", "inner 12"]
    edited = doc.set_value(inner[0], "inner 4")
    assert [e.value for e in edited.find("gaps") if e.value.startswith("inner")] == [
        "inner 4",
        "inner 12",
    ]


def test_i3_block_membership() -> None:
    doc = parsers.i3.parse(fixture_text("i3"))
    bar = [e for e in doc.entries() if e.block == ("bar",)]
    assert any(e.key == "status_command" for e in bar)
    colors = [e for e in doc.entries() if e.block == ("bar", "colors")]
    assert any(e.key == "background" and e.value == "#1e1e2e" for e in colors)
    mode = [e for e in doc.entries() if e.block == ('mode "resize"',)]
    assert mode and all(e.key.startswith("bind") for e in mode)


def test_i3_include_is_reported() -> None:
    doc = parsers.i3.parse(fixture_text("i3"))
    assert doc.includes() == ["~/.config/i3/extra.conf"]


def test_polybar_colour_is_a_value_not_a_comment() -> None:
    doc = parsers.polybar.parse(fixture_text("polybar"))
    assert doc.get("background", section="bar/main") == "#1e1e2e"
    assert doc.get("foreground", section="bar/main") == "#cdd6f4"


def test_polybar_semicolon_inside_font_is_not_a_comment() -> None:
    doc = parsers.polybar.parse(fixture_text("polybar"))
    assert doc.get("font-0", section="bar/main").endswith(";2")


def test_polybar_hash_inside_format_is_not_a_comment() -> None:
    doc = parsers.polybar.parse(fixture_text("polybar"))
    label = doc.get("label", section="module/cpu")
    assert label == "CPU %{F#f38ba8}%percentage%%{F-}"


def test_polybar_inline_comment_is_split_but_preserved() -> None:
    text = "[bar/x]\nwidth = 100% ; half of it\n"
    doc = parsers.polybar.parse(text)
    assert doc.get("width", section="bar/x") == "100%"
    assert doc.render() == text


def test_polybar_duplicate_key_keeps_both() -> None:
    doc = parsers.polybar.parse(fixture_text("polybar"))
    intervals = doc.find("interval", section="module/cpu")
    assert [e.value for e in intervals] == ["1", "2"]


def test_polybar_sections_and_inheritance() -> None:
    doc = parsers.polybar.parse(fixture_text("polybar"))
    assert parsers.polybar.bars(doc) == ["bar/main", "bar/second"]
    assert "module/cpu" in parsers.polybar.modules(doc)
    assert parsers.polybar.inherit_chain(doc, "bar/second") == ["bar/second", "bar/main"]
    assert parsers.polybar.resolved_value(doc, "bar/second", "height") == "28"


def test_polybar_includes_are_reported() -> None:
    doc = parsers.polybar.parse(fixture_text("polybar"))
    assert doc.includes() == ["modules.ini"]


def test_picom_nested_group_values_are_addressable() -> None:
    doc = parsers.picom.parse(fixture_text("picom"))
    assert doc.get("wintypes.tooltip.opacity") == "0.85"
    assert doc.get("wintypes.dock.clip-shadow-above") == "true"


def test_picom_lists_stay_opaque() -> None:
    doc = parsers.picom.parse(fixture_text("picom"))
    keys = [e.key for e in doc.entries()]
    assert "rules" not in keys
    assert not any(k.startswith("rules.") for k in keys)
    assert not any(k.startswith("animations.") for k in keys)


def test_picom_duplicate_key_keeps_both() -> None:
    doc = parsers.picom.parse(fixture_text("picom"))
    assert [e.value for e in doc.find("shadow-radius")] == ["12", "16"]


def test_picom_comments_of_every_flavour_survive() -> None:
    text = fixture_text("picom")
    doc = parsers.picom.parse(text)
    assert doc.render() == text
    assert "/* a block comment" in doc.render()
    assert "// C-style line comment" in doc.render()


def test_picom_include_is_reported() -> None:
    doc = parsers.picom.parse(fixture_text("picom"))
    assert doc.includes() == ["extra-picom.conf"]


def test_dunst_rule_sections_are_identified() -> None:
    doc = parsers.dunst.parse(fixture_text("dunst"))
    assert parsers.dunst.rules(doc) == ["ignore-volume", "spotify"]
    # dunst values keep their quotes verbatim, so the UI can write them back
    assert doc.get("appname", section="spotify") == '"Spotify"'


def test_dunst_values_keep_their_quotes() -> None:
    doc = parsers.dunst.parse(fixture_text("dunst"))
    assert doc.get("background", section="urgency_low") == '"#222222"'


def test_dunst_format_string_survives() -> None:
    doc = parsers.dunst.parse(fixture_text("dunst"))
    assert doc.get("format", section="global") == '"<b>%s</b>\\n%b"'
