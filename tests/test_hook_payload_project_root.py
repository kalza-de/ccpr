"""`payload.project_root_from_payload()`: `$CLAUDE_PROJECT_DIR` first, then the
payload's `cwd`, else `None`. One definition for every hook that needs the root.
"""

from pathlib import Path

import pytest

from ccpr.hooks.payload import project_root_from_payload


def test_claude_project_dir_wins_over_the_payload_cwd():
    root = project_root_from_payload({"cwd": "/from/cwd"}, {"CLAUDE_PROJECT_DIR": "/from/env"})

    assert root == Path("/from/env")


def test_the_payload_cwd_is_the_fallback():
    assert project_root_from_payload({"cwd": "/from/cwd"}, {}) == Path("/from/cwd")


@pytest.mark.parametrize("env", [{}, None, {"CLAUDE_PROJECT_DIR": ""}])
def test_no_root_is_none_and_an_empty_value_counts_as_unset(env):
    assert project_root_from_payload({}, env) is None


def test_a_wrong_typed_cwd_still_raises_like_every_payload_accessor():
    with pytest.raises(TypeError):
        project_root_from_payload({"cwd": 5}, {})
