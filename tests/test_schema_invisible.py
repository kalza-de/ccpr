"""Tests for the invisible-character guard.

The engine parses YAML frontmatter that a human never fully sees
rendered (editors often hide zero-width/format characters). A single
invisible U+FFFC once landed right before a `tools:` key in an agent
file and silently disabled the field -- this module exists to catch
that class of bug before YAML parsing ever runs.
"""

from ccpr.schema.invisible import find_invisible_characters


def test_clean_text_has_no_findings():
    text = "name: demo\ndescription: a normal agent\n"

    assert find_invisible_characters(text) == []


def test_tab_and_newline_are_allowed():
    text = "name:\tdemo\nsecond line\n"

    assert find_invisible_characters(text) == []


def test_zero_width_space_is_flagged_with_line_and_column():
    # U+200B ZERO WIDTH SPACE sits right after "demo".
    text = "name: demo​\n"

    findings = find_invisible_characters(text)

    assert findings == [(1, 11, 0x200B)]


def test_object_replacement_character_before_tools_is_flagged():
    # Regression case: this exact placement once silently disabled the
    # `tools:` field because the char is invisible in most editors.
    text = "name: demo\n￼tools: Read, Write\n"

    findings = find_invisible_characters(text)

    assert findings == [(2, 1, 0xFFFC)]


def test_bom_in_the_middle_of_a_file_is_flagged():
    text = "name: demo\ndescription: has a ﻿ mid-file BOM\n"

    findings = find_invisible_characters(text)

    assert (2, 20, 0xFEFF) in findings


def test_bidi_control_character_is_flagged():
    # U+202E RIGHT-TO-LEFT OVERRIDE
    text = "name: demo‮\n"

    findings = find_invisible_characters(text)

    assert findings == [(1, 11, 0x202E)]


def test_line_separator_character_does_not_shift_later_line_numbers():
    # U+2028 LINE SEPARATOR is not itself flagged (category Zl, not in
    # the forbidden set), but str.splitlines() treats it as a line
    # break too -- the scanner must count physical "\n"-delimited
    # lines only, or a later finding's reported line drifts by one.
    text = "a b\n​c\n"

    findings = find_invisible_characters(text)

    assert findings == [(2, 1, 0x200B)]


def test_multiple_findings_are_all_reported_in_order():
    text = "a​b​c\n"

    findings = find_invisible_characters(text)

    assert findings == [(1, 2, 0x200B), (1, 4, 0x200B)]
