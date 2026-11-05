"""The handbook's `ccpr check` bullet on malformed constitution lines
(docs/handbook/commands.md), pinned claim by claim. The behaviour is pinned in
test_cli_check_constitution.py (warning per line, markers, sections, line
numbers) and tests/hooks/test_subagent_start.py (the subagent context note).
"""

from pathlib import Path

import pytest

COMMANDS_HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"
BULLET_START = "- **Malformed constitution lines:**"

PINNED_PHRASES = [
    "a run without paths warns once per malformed rule line in `.claude/rules/constitution.md`,",
    "and the subagent context names the skipped lines;",
    "a malformed rule line is a list item (`-`, `*` or `+` followed by a space)",
    "in `## Must` or `## Should` that is not `- C<n>: <sentence>`.",
]


def _bullet():
    text = COMMANDS_HANDBOOK.read_text(encoding="utf-8")
    start = text.index(BULLET_START)
    block = text[start + len(BULLET_START) :].split("\n- ", 1)[0].split("\n\n", 1)[0]
    return " ".join(block.split())


@pytest.mark.parametrize("phrase", PINNED_PHRASES)
def test_the_check_bullet_states(phrase):
    assert phrase in _bullet()


def test_the_check_bullet_holds_nothing_but_pinned_sentences():
    rest = _bullet()
    for phrase in PINNED_PHRASES:
        rest = rest.replace(phrase, "")
    assert rest.strip() == ""
