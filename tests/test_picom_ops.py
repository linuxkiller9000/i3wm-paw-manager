"""Every operator the builder can emit, checked against the real picom.

A builder that offers an operator picom does not parse hands the user a config
picom refuses to start with, so the operators are put in front of the binary
itself, not in front of the schema that produced them.
"""

from __future__ import annotations

import os
import shutil

import pytest

from i3paw.schema import conditions
from i3paw.tools.picom import check_picom

PICOM_BIN = os.environ.get("I3PAW_PICOM_BIN") or shutil.which("picom")


def clauses() -> list[str]:
    """One clause per operator, for a text target and for a numeric one."""
    out: list[str] = []
    for op in conditions.STRING_OPS + tuple("!" + o for o in conditions.STRING_OPS):
        out.append(conditions.render(conditions.Match("name", op, "x")))
    for op in conditions.NUMERIC_OPS + tuple("!" + o for o in conditions.NUMERIC_OPS):
        out.append(conditions.render(conditions.Match("width", op, "10")))
    return out


def quoted(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def test_the_operator_lists_are_the_ones_picom_documents():
    assert conditions.STRING_OPS == (
        "=",
        "*=",
        "^=",
        "%=",
        "~=",
        "?=",
        "*?=",
        "^?=",
        "%?=",
        "~?=",
    )
    assert conditions.NUMERIC_OPS == ("=", ">", "<", ">=", "<=")


def test_star_question_equals_is_one_operator_not_two_concatenated():
    match = conditions.Match("class_g", "*?=", "Firefox")
    assert match.op == "*?="
    assert conditions.render(match) == 'class_g *?= "Firefox"'
    assert conditions.parse('class_g *?= "Firefox"').op == "*?="


def test_the_builder_only_offers_the_operators_a_target_holds():
    assert conditions.operators_for("width") == conditions.NUMERIC_OPS
    assert conditions.operators_for("name") == conditions.STRING_OPS
    assert conditions.operators_for("_NET_WM_STATE") == conditions.STRING_OPS


@pytest.mark.skipif(not PICOM_BIN, reason="set I3PAW_PICOM_BIN to run picom itself")
def test_picom_accepts_every_operator_the_builder_can_emit():
    rules = ",\n\t".join("{ match = %s; opacity = 0.9; }" % quoted(c) for c in clauses())
    text = 'backend = "xrender";\nrules = (\n\t%s,\n);\n' % rules
    ok, _checked_by, message = check_picom(text, PICOM_BIN, timeout=3)
    assert ok, message


@pytest.mark.skipif(not PICOM_BIN, reason="set I3PAW_PICOM_BIN to run picom itself")
def test_picom_accepts_the_clause_in_the_rules_screenshot():
    text = 'backend = "xrender";\nrules = (\n\t{ match = "class_g *?= \\"Firefox\\""; opacity = 0.9; },\n);\n'
    ok, _checked_by, message = check_picom(text, PICOM_BIN, timeout=3)
    assert ok, message
