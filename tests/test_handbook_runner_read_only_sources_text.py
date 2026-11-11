"""The handbook sentence that runner sessions may read the source directories outside the project,
and only read them (docs/handbook/commands.md `sprint run`, docs/handbook/ending-a-run.md section 4).
The behaviour is pinned in test_sprintrun_source_read_rules.py and test_cli_sprint_run.py.
"""

from pathlib import Path

import pytest

HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook"
SENTENCE = (
    "A session may also read, and only read, the directories the recipe steps come from when they lie outside the "
    "project (the ccpr data directory, `recipe_sources` entries)."
)
ANCHORS = {
    "commands.md": "Each session is a headless `claude -p` run in the project root",
    "ending-a-run.md": "Each session is a `claude -p` call with `--permission-mode acceptEdits`",
}


def _paragraph(name):
    text = (HANDBOOK / name).read_text(encoding="utf-8")
    start = text.index(ANCHORS[name])
    return " ".join(text[start:].split("\n\n", 1)[0].split())


@pytest.mark.parametrize("name", sorted(ANCHORS))
def test_the_session_paragraph_states_that_sessions_may_only_read_outside_sources(name):
    assert SENTENCE in _paragraph(name)
