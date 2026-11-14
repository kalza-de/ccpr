"""The handbook sentences about the `last output` part of the park text, each pinned to the test that makes it true."""

import re
from pathlib import Path

ENDING = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "ending-a-run.md"
RUN_TESTS = Path(__file__).resolve().parent / "test_cli_sprint_run.py"

# sentence -> tests (in test_cli_sprint_run.py) that make it true
PINS = {
    '<branch note>; last output: "<text>"; log: <path>`': [
        "test_a_session_that_ended_with_a_message_and_no_result_is_parked_with_its_last_output"
    ],
    "the last 300 characters of the session log (its final message)": [
        "test_only_the_last_300_characters_of_a_long_final_message_are_kept"
    ],
    "with the worktrees directory, the project root and the home directory replaced by `<worktrees>`, `<project>` and `~`": [
        "test_absolute_paths_in_the_session_output_are_replaced_in_the_ticket_and_the_summary"
    ],
    "whitespace collapsed to single spaces": [
        "test_a_session_that_ended_with_a_message_and_no_result_is_parked_with_its_last_output"
    ],
    "control characters shown as `\\xHH`": [
        "test_a_control_sequence_in_the_session_output_does_not_reach_the_ticket_or_terminal_raw"
    ],
    "with `…` in front when it was cut": ["test_only_the_last_300_characters_of_a_long_final_message_are_kept"],
    "a log that is empty or cannot be read adds no `last output` part": [
        "test_a_session_without_output_is_parked_without_a_last_output_part",
        "test_an_unreadable_session_log_adds_no_last_output_and_invalid_bytes_are_replaced",
    ],
}


def test_the_last_output_sentences_are_in_the_handbook():
    text = " ".join(ENDING.read_text(encoding="utf-8").split())
    for sentence in PINS:
        assert sentence in text


def test_every_named_behaviour_test_exists():
    source = RUN_TESTS.read_text(encoding="utf-8")
    for names in PINS.values():
        for name in names:
            assert re.search(rf"^def {name}\(", source, re.M)
