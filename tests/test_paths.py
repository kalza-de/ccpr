"""Tests for `ccpr.paths` -- shared project-root detection."""

from pathlib import Path

from ccpr.paths import detect_project_root


def test_parent_of_dot_ccpr_is_the_project_root():
    ccpr_root = Path("/some/project/.ccpr")

    assert detect_project_root(ccpr_root) == Path("/some/project")


def test_non_dot_ccpr_directory_name_has_no_detected_project_root():
    ccpr_root = Path("/checkouts/ccpr-dev")

    assert detect_project_root(ccpr_root) is None
