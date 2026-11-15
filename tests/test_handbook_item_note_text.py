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
    "`ask` reads the item again before it writes",  # test_ask_keeps_a_concurrent_edit_and_appends_the_question_once
    "and, if the text changed, appends the question to the fresh text,",
    "up to three attempts, as `item note` does;",
    "a change that lands after the last check and before the write can still lose one question.",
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
