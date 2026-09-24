"""Tests for frontmatter extraction (`--- YAML ---` block + body)."""

import pytest

from ccpr.schema.frontmatter import FrontmatterError, extract_frontmatter


def test_extracts_yaml_text_and_body():
    content = "---\nname: demo\nversion: 1\n---\nHello body.\n"

    fm = extract_frontmatter(content)

    assert fm.text == "name: demo\nversion: 1"
    assert fm.body == "Hello body.\n"


def test_start_line_points_at_first_yaml_line():
    content = "---\nname: demo\n---\nbody\n"

    fm = extract_frontmatter(content)

    assert fm.start_line == 2


def test_body_start_line_points_after_closing_delimiter():
    content = "---\nname: demo\n---\nbody\n"

    fm = extract_frontmatter(content)

    assert fm.body_start_line == 4


def test_missing_opening_delimiter_raises():
    content = "name: demo\n---\nbody\n"

    with pytest.raises(FrontmatterError):
        extract_frontmatter(content)


def test_missing_closing_delimiter_raises():
    content = "---\nname: demo\nbody without closing fence\n"

    with pytest.raises(FrontmatterError):
        extract_frontmatter(content)


def test_empty_file_raises():
    with pytest.raises(FrontmatterError):
        extract_frontmatter("")


def test_crlf_delimiters_are_not_silently_treated_as_absent():
    # A `---\r\n` delimiter must still be recognised as a fence, not
    # silently read as "no frontmatter block found".
    content = "---\r\nname: demo\r\n---\r\nbody\r\n"

    fm = extract_frontmatter(content)

    assert fm.text == "name: demo"
    assert fm.body == "body\n"
