"""Pins the `ccpr item note` section of docs/handbook/commands.md. The behaviour
behind each claim is tested in test_engine_itemflow.py (test_note_*) and
test_commands_workitem_cmd.py (test_item_note_*).
"""

from pathlib import Path

COMMANDS = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"


def _section():
    text = COMMANDS.read_text(encoding="utf-8")
    start = text.index("### `ccpr item note`\n")
    end = text.index("### `ccpr milestone`\n")
    return " ".join(text[start:end].split())


PINNED = (
    'ccpr item note [--json] <id> "<note>"',  # test_item_note_appends_the_note_and_keeps_the_state
    "Appends `- <today>: <note>` to the very end of the item's text, after one blank line,",
    "in any state (also `done` and `wont-do`).",  # test_note_works_on_a_done_item_and_an_item_in_no_sprint
    "The old text stays in front of it, except that its trailing newlines become exactly one;",
    "no field, state or section changes.",  # test_note_changes_no_field
    "If the last heading of the text is `## Open Questions`, `## Answered Questions` or `## Acceptance Log`,",
    # test_note_after_a_managed_last_section_starts_a_notes_section
    "the note goes under a new `## Notes` heading, so it does not become an entry of that section.",
    "The note is folded to one line, non-empty, at most 2000 characters; otherwise nothing is written.",
    "Prints the updated item.",  # test_item_note_prints_the_item_without_json
    "Before it writes, it reads the text again;",  # test_note_keeps_a_concurrent_edit_and_appends_the_note_once
    "if another note, an `item ask` or a manual edit changed the text in the meantime,",
    "it appends the note to the fresh text and checks again, up to three attempts.",
    "A change that lands after the last check and before the write is still lost,",
    "in the files store and in YouTrack alike.",
    "If the text changed on every attempt,",  # test_an_item_that_changes_on_every_read_is_not_written_after_three_attempts
    "nothing is written and the command fails naming the item and asking you to run it again.",
)
ASK_BULLET = (
    "`ask` and `reject` read the item again before they write",
    # test_ask_keeps_a_concurrent_edit_and_appends_the_question_once, test_reject_keeps_a_concurrent_body_edit
    "and, if the text changed, append to the fresh text,",
    "up to three attempts, as `item note` does.",
    "On every read they check again what they checked first and refuse with the same message:",
    "`ask` that the item is not `done` or `wont-do` and is in a sprint,",
    # test_ask_refuses_an_item_that_became_finished_together_with_a_body_edit,
    # test_ask_refuses_an_item_taken_out_of_its_sprint_after_the_first_read
    "`reject` that it is still `resolved`;",  # test_reject_refuses_an_item_set_done_after_the_first_read_and_writes_nothing
    "a change of the state alone, with an unchanged text, is refused too.",
    # test_ask_refuses_an_item_whose_state_alone_changed_to_done_after_the_first_read
    "A change that lands after the last check and before the write can still lose one entry.",
)


def test_the_item_note_section_holds_every_pinned_sentence():
    section = _section()
    for sentence in PINNED:
        assert sentence in section, sentence


def test_the_item_note_limit_is_the_engine_limit():
    from ccpr.engine import itemflow

    assert itemflow.MAX_TEXT_LENGTH == 2000


def test_the_item_ask_bullet_holds_every_pinned_sentence():
    text = " ".join(COMMANDS.read_text(encoding="utf-8").split())
    start = text.index("The text of `ask` and `reject` is folded")
    bullet = text[start : text.index("- Commit (`files`)", start)]
    for sentence in ASK_BULLET:
        assert sentence in bullet, sentence
    assert "same instant" not in bullet
