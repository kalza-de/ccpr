"""The handbook's `ccpr check` "No paths" bullet (docs/handbook/commands.md) on
the two extra sources the resolver reads, pinned claim by claim. The behaviour
is pinned in test_cli_check_sources.py.
"""

from pathlib import Path

import pytest

COMMANDS_HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"
BULLET_START = "- **No paths:**"

PINNED_PHRASES = [
    "The resolver also checks the project's `.ccpr-custom/`",
    "(its recipes and phases)",
    "and each directory named in `recipe_sources` of `ccpr.config.yml`:",
    "an error in their files is reported,",
    "but the files are not counted in `N file(s) checked`.",
]


def _bullet():
    text = COMMANDS_HANDBOOK.read_text(encoding="utf-8")
    start = text.index(BULLET_START)
    block = text[start:].split("\n- ", 1)[0]
    return " ".join(block.split())


@pytest.mark.parametrize("phrase", PINNED_PHRASES)
def test_the_no_paths_bullet_states(phrase):
    assert phrase in _bullet()
