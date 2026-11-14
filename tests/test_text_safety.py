"""Tests for `ccpr.text_safety.sanitize_for_terminal()` (IC-58 pentest
MEDIUM-002) -- the shared helper every human-readable print of
tracker-sourced text (from both `ccpr.commands` and
`ccpr.engine.workitems`) is routed through.
"""

import pytest

from ccpr.text_safety import sanitize_for_terminal


def test_none_passes_through_unchanged():
    assert sanitize_for_terminal(None) is None


def test_plain_text_is_unchanged():
    assert sanitize_for_terminal("Add login form") == "Add login form"


def test_esc_is_neutralised_by_default():
    hostile = "pwned\x1b]0;pwned\x07"
    result = sanitize_for_terminal(hostile)

    assert "\x1b" not in result
    assert "\x07" not in result
    assert "\\x1b" in result
    assert "\\x07" in result


def test_csi_erase_line_is_neutralised():
    hostile = "\x1b[2K spoofed title"
    result = sanitize_for_terminal(hostile)

    assert "\x1b" not in result
    assert "\\x1b[2K" in result


def test_del_and_c1_control_are_neutralised():
    hostile = "a\x7fb\x9bc"
    result = sanitize_for_terminal(hostile)

    assert "\x7f" not in result
    assert "\x9b" not in result
    assert "\\x7f" in result
    assert "\\x9b" in result


def test_single_line_field_neutralises_embedded_newline_and_carriage_return():
    # A title/name is always displayed on exactly one line -- an
    # embedded "\n"/"\r" is a line-count-changing/overwrite primitive,
    # not legitimate single-line content.
    hostile = "spoofed\r\x1b[2Kfake next line\nreal next line"
    result = sanitize_for_terminal(hostile)

    assert "\n" not in result
    assert "\r" not in result
    assert "\\x0a" in result
    assert "\\x0d" in result


def test_multiline_body_keeps_newline_and_tab_but_still_strips_carriage_return():
    body = "Steps:\n\t1. do a thing\r\x1b[2Kfake\n2. verify"
    result = sanitize_for_terminal(body, multiline=True)

    assert "\n" in result
    assert "\t" in result
    assert "\r" not in result
    assert "\x1b" not in result
    assert "\\x0d" in result
    assert "\\x1b[2K" in result


@pytest.mark.parametrize(
    "char",
    ["\u200b", "\u200f", "\u2028", "\u2029", "\u202a", "\u202e", "\u2066", "\u2069", "\ufeff", "\U000e0041"],
)
def test_invisible_and_bidi_format_characters_are_neutralised(char):
    result = sanitize_for_terminal(f"a{char}b")

    assert char not in result
    assert result.startswith("a\\") and result.endswith("b")


def test_ordinary_non_ascii_text_is_unchanged():
    assert sanitize_for_terminal("Ünïcode ✓ 日本語") == "Ünïcode ✓ 日本語"


def test_hook_context_strips_exactly_the_shared_invisible_set_minus_collapsed_whitespace():
    # The two sanitizers (terminal escaping here, hook-context stripping) must
    # agree on what counts as an invisible/control character. The hook leaves
    # tab, LF, CR and the line/paragraph separators to its whitespace collapse.
    from ccpr import text_safety
    from ccpr.hooks import context

    left_to_whitespace_collapse = {0x09, 0x0A, 0x0D, 0x2028, 0x2029}

    disagreements = [
        codepoint
        for codepoint in range(0x110000)
        if bool(context._CONTROL_CHARS_RE.match(chr(codepoint)))
        != (codepoint in text_safety.INVISIBLE_CODEPOINTS and codepoint not in left_to_whitespace_collapse)
    ]

    assert disagreements == []


@pytest.mark.parametrize("char", ["\u202e", "\U000e0041", "\u200b", "\u009b"])
def test_both_sanitizers_remove_these_fixed_code_points(char):
    # Literal anchors for the agreement test above: if the shared set ever lost
    # one of these, both sides would still agree with each other.
    from ccpr.hooks import context

    assert char not in sanitize_for_terminal(f"a{char}b")
    assert context._sanitize(f"a{char}b") == "ab"


@pytest.mark.parametrize("multiline", [False, True])
def test_a_surrogateescape_byte_is_shown_as_its_hex_escape(multiline):
    result = sanitize_for_terminal("a\udcffb", multiline=multiline)

    assert result == "a\\xffb"
    result.encode("utf-8")


@pytest.mark.parametrize("multiline", [False, True])
def test_any_other_lone_surrogate_is_shown_as_a_unicode_escape(multiline):
    result = sanitize_for_terminal("\ud800x\udc7f", multiline=multiline)

    assert result == "\\ud800x\\udc7f"
    result.encode("utf-8")
