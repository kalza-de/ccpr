"""The handbook sentence that runner sessions may read the source directories outside the project,
and only read them (docs/handbook/commands.md `sprint run`, docs/handbook/ending-a-run.md section 4).
The behaviour is pinned in test_sprintrun_source_read_rules.py and test_cli_sprint_run.py.
"""

from pathlib import Path

import pytest

HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook"
SENTENCE = (
    "A session may also read, and only read, the directories the recipe steps come from when they lie outside the "
    "project (the ccpr data directory, `recipe_sources` entries) and, for a directory reached through a symlink, "
    "the link path as well as its target."
)
VERIFIED_SENTENCE = (
    "That read access was verified live with Claude Code 2.1.322 for the installed ccpr data directory, "
    "directly and through a symlink."
)
ANCHORS = {
    "commands.md": "Each session is a headless `claude -p` run in the project root",
    "ending-a-run.md": "Each session is a `claude -p` call with `--permission-mode acceptEdits`",
}
PARAGRAPHS = {"commands.md": 1, "ending-a-run.md": 2}  # paragraphs from the anchor that hold the sentence


def _text_from_anchor(name):
    text = (HANDBOOK / name).read_text(encoding="utf-8")
    return text[text.index(ANCHORS[name]) :]


def _paragraphs(name, count):
    return " ".join(" ".join(_text_from_anchor(name).split("\n\n")[:count]).split())


@pytest.mark.parametrize("name", sorted(ANCHORS))
def test_the_session_paragraph_states_that_sessions_may_only_read_outside_sources(name):
    assert SENTENCE in _paragraphs(name, PARAGRAPHS[name])


def test_the_ending_a_run_read_sentence_stands_apart_from_the_not_verified_live_sentence():
    paragraphs = [" ".join(p.split()) for p in _text_from_anchor("ending-a-run.md").split("\n\n")]

    read_paragraph = next(p for p in paragraphs if SENTENCE in p)
    assert not paragraphs[0].endswith("verified live. " + SENTENCE) and SENTENCE not in paragraphs[0]
    assert paragraphs[0].endswith("is not verified live.")
    assert read_paragraph.endswith(SENTENCE + " " + VERIFIED_SENTENCE)
