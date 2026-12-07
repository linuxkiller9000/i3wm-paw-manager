"""The documentation parser: what it reads, and what it refuses to guess.

The two misreads this exists for are here as fixtures: an action command that
starts with #, and a bar example on a module page. Both produced a wrong table
when they were read by eye.
"""

from __future__ import annotations

import pytest

from i3paw.schema import polybar_docs as docs
from i3paw.schema.model import BOOL, COLOR, FLOAT, INT, STRING

BSPWM_PAGE = """\
This module shows desktops.

### Basic settings
```ini
[module/bspwm]
type = internal/bspwm

pin-workspaces = true
fuzzy-match = true

; Scroll through workspaces
scroll-up = #bspwm.prev
scroll-down = #bspwm.next

label-focused-foreground = #ffffff
label-focused = %icon%
```

### The bar
```ini
[bar/top]
modules-left = bspwm
inherit = bar/base
separator = |
```
"""

FS_PAGE = """\
```ini
[module/filesystem]
type = internal/fs
interval = 10
mount-0 = /
warn-percentage = 75
```
"""

BROKEN_PAGE = """\
```ini
[bar/top]
modules-left = cpu
```
"""


def test_an_action_that_starts_with_a_hash_is_not_a_colour():
    found = {option.name: option for option in docs.options(BSPWM_PAGE, "bspwm")}
    assert found["scroll-up"].kind == STRING
    assert found["scroll-up"].example == "#bspwm.prev"
    assert found["label-focused-foreground"].kind == COLOR


def test_keys_that_appear_only_in_a_bar_example_are_not_options():
    names = [option.name for option in docs.options(BSPWM_PAGE, "bspwm")]
    assert "modules-left" not in names
    assert "inherit" not in names
    assert "separator" not in names
    assert "pin-workspaces" in names


def test_types_come_from_the_documented_example_and_the_key_itself():
    found = {option.name: option for option in docs.options(FS_PAGE, "filesystem")}
    assert found["interval"].kind == FLOAT, "a duration, even when written as 10"
    assert found["warn-percentage"].kind == INT
    assert found["mount-0"].kind == STRING


def test_a_duration_is_a_float_even_when_the_example_is_whole():
    page = "```ini\n[module/cpu]\ntype = internal/cpu\ninterval = 1\n```\n"
    assert docs.options(page, "cpu")[0].kind == FLOAT


def test_a_page_with_no_section_for_the_module_fails_and_names_the_page():
    with pytest.raises(docs.DocError) as caught:
        docs.options(BROKEN_PAGE, "cpu", page="Module:-cpu.md")
    assert "Module:-cpu.md" in str(caught.value)
    assert "no [module/cpu]" in str(caught.value)


def test_a_section_that_sets_no_options_fails_too():
    page = "```ini\n[module/cpu]\ntype = internal/cpu\n```\n"
    with pytest.raises(docs.DocError):
        docs.options(page, "cpu")


def test_a_missing_page_is_named_rather_than_skipped():
    with pytest.raises(docs.DocError) as caught:
        docs.options_from_pages({}, {"cpu": "Module:-cpu.md"})
    assert "Module:-cpu.md" in str(caught.value)


def test_tags_are_read_from_the_comments_only():
    page = "; Available tags:\n;   <label> (default)\n;   <bar-load>\nlabel = <label>\n"
    assert docs.tags(page) == ("label", "bar-load")


def test_a_bool_is_read_from_the_documented_example():
    page = "```ini\n[module/bspwm]\ntype = internal/bspwm\npin-workspaces = true\n```\n"
    assert docs.options(page, "bspwm")[0].kind == BOOL


def test_a_block_that_continues_the_same_section_is_read_too():
    page = """```ini
[module/title]
type = internal/xwindow
```

### Additional formatting
```ini
; Available tags:
;   <label> (default)
format = <label>
format-padding = 4
```
"""
    found = {option.name: option for option in docs.options(page, "xwindow", section="title")}
    assert set(found) == {"format", "format-padding"}
    assert found["format-padding"].kind == INT


# -- the table the parser produced ----------------------------------------


def test_no_module_option_is_an_action_command_read_as_a_colour():
    from i3paw.schema import modules as module_schema

    for module in module_schema.MODULES:
        for setting in module.settings:
            if setting.name.startswith(("click-", "scroll-", "double-click-")):
                assert setting.kind != COLOR, f"{module.name}.{setting.name}"


def test_a_key_from_a_bar_example_is_not_an_option_of_any_module():
    """The pages show [bar/...] blocks, and those keys belong to the bar.

    scroll-up on the i3 and bspwm pages is a bar-level handler written with a
    module's name in it, not an option the module reads.
    """
    from i3paw.schema import modules as module_schema

    for module in module_schema.MODULES:
        for key in ("modules-left", "modules-center", "modules-right", "inherit", "separator"):
            assert key not in module.keys, f"{module.name} gained {key} from an example"
    for module in module_schema.MODULES:
        if module.name in ("i3", "bspwm", "xworkspaces"):
            assert "scroll-up" not in module.keys, module.name


def test_the_modules_with_no_page_say_where_their_settings_live():
    from i3paw.schema import modules as module_schema

    tray = module_schema.BY_NAME["tray"]
    assert tray.keys == ("format",)
    assert "tray-*" in tray.blurb
    counter = module_schema.BY_NAME["counter"]
    assert counter.keys == ("format",)
    assert module_schema.module_for("internal/fs").name == "filesystem"
