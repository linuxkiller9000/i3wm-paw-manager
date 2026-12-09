"""Rules: the sections dunst applies in order, and the two halves of one.

A rule is a section with a name of its own. Its filters decide whether it applies
and the rest of its keys change the notification, and dunst keeps that split in
``struct rule`` rather than in the manual. The tests here are about that split,
about the three fields dunst lists as global while a rule can set them, and about
which file a change to a rule goes to.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from i3paw.config.backup import Guard
from i3paw.config.paths import Discovery
from i3paw.schema import dunst as schema
from i3paw.tools.dunst import DunstSession

from conftest import FIXTURES


def dunst_session(tmp_path: Path, *, extra: str = "", drop_in: str = "") -> DunstSession:
    """A session over the fixtures, with optional text added to the files."""
    folder = tmp_path / "dunst"
    folder.mkdir(exist_ok=True)
    text = (FIXTURES / "dunst" / "dunstrc").read_text(encoding="utf-8")
    (folder / "dunstrc").write_text(text + extra, encoding="utf-8")
    drop = folder / "dunstrc.d"
    drop.mkdir(exist_ok=True)
    for name in ("10-font", "50-timeout"):
        body = (FIXTURES / "dunst" / "dunstrc.d" / name).read_text(encoding="utf-8")
        if name == "50-timeout" and drop_in:
            body += drop_in
        (drop / name).write_text(body, encoding="utf-8")
    files = [folder / "dunstrc", drop / "10-font", drop / "50-timeout"]
    discovery = Discovery(tool="dunst", primary=folder / "dunstrc", exists=True, files=files)
    return DunstSession(
        discovery,
        Guard(data_root=tmp_path / "data", git=True),
        reload=lambda: None,
        running=lambda: True,
    )


# -- which sections are rules ---------------------------------------------
def test_a_rule_is_any_section_dunst_does_not_own(tmp_path):
    session = dunst_session(tmp_path)
    assert session.rules() == ["ignore-volume", "spotify"]
    for name in ("global", "experimental", "urgency_low", "urgency_normal"):
        assert not session.is_rule(name)


def test_the_rules_come_back_in_the_order_dunst_applies_them(tmp_path):
    session = dunst_session(
        tmp_path,
        extra="\n[zzz]\n    appname = \"zzz\"\n",
    )
    assert session.rules()[-1] == "zzz"


# -- the two halves of a rule ---------------------------------------------
def test_the_rule_fields_are_the_ones_dunst_s_own_struct_lists():
    assert len(schema.MATCH_FIELDS) == 9
    assert len(schema.SET_FIELDS) == 30
    assert len(schema.RULES) == 9 + 30


def test_a_rule_field_is_either_a_filter_or_a_change_and_never_both():
    both = set(schema.MATCH_FIELDS) & set(schema.SET_FIELDS)
    assert both == set()
    for name in schema.MATCH_FIELDS + schema.SET_FIELDS:
        assert schema.rule_field(name) is not None, name


@pytest.mark.parametrize(
    "key,kind",
    [("background", schema.COLOR), ("foreground", schema.COLOR), ("frame_color", schema.COLOR)],
)
def test_a_rule_field_keeps_its_config_name_where_the_struct_member_differs(key, kind):
    """dunst writes background, fg is the member it fills.

    The page has to offer the name the file uses, so the split maps the member
    back to the config name rather than showing ``bg`` as a key.
    """
    setting = schema.rule_field(key)
    assert setting is not None
    assert setting.kind == kind
    assert setting.name == key


def test_the_three_fields_dunst_lists_as_global_are_also_rule_fields():
    """format, min_icon_size and max_icon_size carry a rule offset.

    Their table entry names the global section, so grouping by section alone
    drops them from the rule list and then a config that sets format in a rule
    looks like a typo. dunst reads them in both places.
    """
    for name in ("format", "min_icon_size", "max_icon_size"):
        assert name in schema.SET_FIELDS
        assert schema.BY_KEY[name].name == name
        assert schema.rule_field(name) is not None


def test_a_rule_may_set_a_format_and_it_is_not_reported_as_unknown(tmp_path):
    session = dunst_session(tmp_path)
    assert session.raw("spotify", "format") is not None
    assert session.unknown_keys("spotify") == []


# -- what a rule section does not read ------------------------------------
def test_a_key_dunst_reads_in_global_is_named_as_such_inside_a_rule(tmp_path):
    session = dunst_session(tmp_path, extra="\n[extra]\n    width = 300\n")
    found = dict(session.unknown_keys("extra"))
    assert "width" in found
    assert "[global]" in found["width"]


def test_a_key_no_dunst_reads_in_a_rule_is_reported_without_a_reason(tmp_path):
    session = dunst_session(tmp_path, extra="\n[extra]\n    colour = red\n")
    found = dict(session.unknown_keys("extra"))
    assert found["colour"] == ""


# -- planning a change to a rule ------------------------------------------
def test_a_change_to_a_rule_field_goes_to_the_file_that_decides_it(tmp_path):
    session = dunst_session(tmp_path)
    # the value goes in unquoted; the document keeps the quoting the line has
    edits = session.plan_changes([("ignore-volume", "appname", "pavucontrol")])
    assert len(edits) == 1
    assert edits[0].path.name == "dunstrc"
    assert 'appname = "pavucontrol"' in edits[0].after
    assert edits[0].after.count("[ignore-volume]") == 1


def test_a_rule_field_set_in_a_drop_in_is_planned_there(tmp_path):
    session = dunst_session(tmp_path, drop_in='\n[spotify]\n    appname = "Spotify"\n')
    assert session.owner("spotify", "appname").name == "50-timeout"
    edits = session.plan_changes([("spotify", "appname", "Spotify Free")])
    assert [edit.path.name for edit in edits] == ["50-timeout"]


def test_a_rule_field_is_checked_against_its_kind_before_it_is_planned(tmp_path):
    session = dunst_session(tmp_path)
    with pytest.raises(ValueError):
        session.plan_changes([("spotify", "min_icon_size", "big")])


def test_a_key_a_rule_cannot_read_is_refused_rather_than_written(tmp_path):
    session = dunst_session(tmp_path)
    with pytest.raises(KeyError):
        session.plan_changes([("spotify", "width", "300")])


# -- adding and removing a rule -------------------------------------------
def test_a_new_rule_is_appended_at_the_end_of_the_file(tmp_path):
    session = dunst_session(tmp_path)
    edit = session.plan_add_rule("thunderbird")
    assert edit.path.name == "dunstrc"
    assert edit.after.rstrip().endswith("[thunderbird]")
    assert edit.after.count("[thunderbird]") == 1


def test_a_rule_name_that_is_taken_is_refused(tmp_path):
    session = dunst_session(tmp_path)
    with pytest.raises(ValueError, match="already a"):
        session.plan_add_rule("spotify")


def test_a_rule_needs_a_name(tmp_path):
    session = dunst_session(tmp_path)
    for name in ("", "   ", "[oops]"):
        with pytest.raises(ValueError, match="needs a name"):
            session.plan_add_rule(name)


def test_removing_a_rule_drops_the_whole_section_and_keeps_the_next_one(tmp_path):
    session = dunst_session(tmp_path)
    edit = session.plan_remove_rule("ignore-volume")
    assert edit.path.name == "dunstrc"
    assert "[ignore-volume]" not in edit.after
    assert "history_ignore" not in edit.after
    assert "[spotify]" in edit.after
    assert "[global]" in edit.after


def test_removing_a_rule_that_is_not_there_is_refused(tmp_path):
    session = dunst_session(tmp_path)
    with pytest.raises(ValueError, match="no \\[nope\\]"):
        session.plan_remove_rule("nope")


def test_a_rule_section_in_a_drop_in_is_removed_from_that_file(tmp_path):
    session = dunst_session(tmp_path, drop_in='\n[dropin-rule]\n    appname = "x"\n')
    assert "dropin-rule" in session.rules()
    edit = session.plan_remove_rule("dropin-rule")
    assert edit.path.name == "50-timeout"
    assert "[dropin-rule]" not in edit.after


# -- what is worth saying about a rule ------------------------------------
def test_a_rule_with_a_filter_is_not_warned_about(tmp_path):
    session = dunst_session(tmp_path)
    assert session.rule_warnings("spotify") == []


def test_a_rule_with_no_filter_is_named_as_matching_everything(tmp_path):
    session = dunst_session(tmp_path, extra="\n[everything]\n    timeout = 5\n")
    warnings = session.rule_warnings("everything")
    assert len(warnings) == 1
    assert "no filter" in warnings[0]


def test_a_rule_with_nothing_in_it_says_so(tmp_path):
    session = dunst_session(tmp_path, extra="\n[empty]\n")
    assert "no settings yet" in session.rule_warnings("empty")[0]


# -- where a rule sits ----------------------------------------------------------
#
# dunst applies rules in file order, and a later rule overrides an earlier one
# that set the same key, so a rule's position decides which one wins. Moving a
# rule has to move the section and nothing else: every line inside it and every
# line outside it keeps its text.


def section_lines(text: str, name: str) -> list[str]:
    """The lines of one section, heading included, without its neighbours."""
    out: list[str] = []
    inside = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            inside = stripped[1:-1] == name
        if inside:
            out.append(line)
    return out


def test_a_rule_is_described_in_the_words_of_its_filters(tmp_path):
    session = dunst_session(tmp_path)
    assert session.describe_rule("ignore-volume") == "matches when the application is volume"
    assert session.describe_rule("spotify") == (
        "matches when the application is Spotify and the icon is spotify"
    )


def test_a_rule_with_no_filter_says_it_matches_every_notification(tmp_path):
    session = dunst_session(tmp_path, extra="\n[catch-all]\n    format = \"x\"\n")
    assert session.describe_rule("catch-all").startswith("matches every notification")
    assert "no filter" in session.describe_rule("catch-all")


def test_a_rule_moves_one_place_later_and_keeps_its_own_lines(tmp_path):
    session = dunst_session(tmp_path)
    edit = session.plan_move_rule("ignore-volume", 1)
    assert edit.summary == "[ignore-volume] moved down"
    assert edit.path.name == "dunstrc"
    assert sorted(edit.before.splitlines()) == sorted(edit.after.splitlines()), (
        "a move changes no line, only where it sits"
    )
    assert section_lines(edit.after, "ignore-volume") == section_lines(edit.before, "ignore-volume")


def order_of(tmp_path, text: str) -> list[str]:
    """The rule order a session reads back from this text, as dunst would."""
    folder = tmp_path / "moved"
    folder.mkdir(exist_ok=True)
    path = folder / "dunstrc"
    path.write_text(text, encoding="utf-8")
    discovery = Discovery(tool="dunst", primary=path, exists=True, files=[path])
    session = DunstSession(
        discovery,
        Guard(data_root=tmp_path / "data", git=True),
        reload=lambda: None,
        running=lambda: True,
    )
    return session.rules()


def test_the_order_after_a_move_is_the_order_dunst_would_read(tmp_path):
    session = dunst_session(tmp_path)
    assert session.rules() == ["ignore-volume", "spotify"]
    edit = session.plan_move_rule("ignore-volume", 1)
    assert order_of(tmp_path, edit.after) == ["spotify", "ignore-volume"]


def test_a_rule_moves_one_place_earlier(tmp_path):
    session = dunst_session(tmp_path)
    edit = session.plan_move_rule("spotify", -1)
    assert edit.summary == "[spotify] moved up"
    assert order_of(tmp_path, edit.after) == ["spotify", "ignore-volume"]


def test_a_rule_already_at_the_edge_is_refused_by_name(tmp_path):
    session = dunst_session(tmp_path)
    with pytest.raises(ValueError, match=r"\[ignore-volume\] is already the first rule"):
        session.plan_move_rule("ignore-volume", -1)
    with pytest.raises(ValueError, match=r"\[spotify\] is already the last rule"):
        session.plan_move_rule("spotify", 1)


def test_a_move_of_a_rule_that_is_not_there_is_refused(tmp_path):
    session = dunst_session(tmp_path)
    with pytest.raises(ValueError, match=r"there is no \[nope\] rule section"):
        session.plan_move_rule("nope", 1)
    with pytest.raises(ValueError, match="a move needs a direction"):
        session.plan_move_rule("spotify", 0)
