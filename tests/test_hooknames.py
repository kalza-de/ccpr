"""The one mapping from a hook name to its kind (`ccpr.hooknames`)."""

import pytest

from ccpr.hooknames import HOOK_KINDS, SAFE_NAME_PATTERN


def test_the_known_hooks_and_their_kinds():
    assert HOOK_KINDS == {
        "team-guard": "guard",
        "session-start": "context",
        "prompt-status": "context",
        "subagent-start": "context",
    }


@pytest.mark.parametrize("name", sorted(HOOK_KINDS))
def test_every_known_name_matches_the_safe_pattern(name):
    assert SAFE_NAME_PATTERN.fullmatch(name)
