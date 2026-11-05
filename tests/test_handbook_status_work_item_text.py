"""The handbook's sentence on the non-epic work item in the `ccpr status`
section (docs/handbook/commands.md), pinned claim by claim. The behaviour is
pinned in test_cli_engine_status_workitems.py
(test_a_run_whose_work_item_is_a_bug_shows_the_item_in_json,
test_a_run_whose_work_item_is_not_an_epic_shows_a_work_item_line_in_text,
test_the_mirror_notice_comes_with_the_item_fields_of_a_non_epic_item).
"""

from pathlib import Path

import pytest

COMMANDS_HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"

PINNED_PHRASES = [
    "For a work item that is not an epic, `--json` has `work_item` with `id`, `title`, `type` and `state`",
    "(and `mirror_notice` when there is one),",
    "and the text has the line `work item: <id> <title> (<state>)`.",
]


def _status_section():
    text = COMMANDS_HANDBOOK.read_text(encoding="utf-8")
    start = text.index("### `ccpr status`")
    return " ".join(text[start + 1 :].split("\n### ", 1)[0].split())


@pytest.mark.parametrize("phrase", PINNED_PHRASES)
def test_the_status_section_states(phrase):
    assert phrase in _status_section()
