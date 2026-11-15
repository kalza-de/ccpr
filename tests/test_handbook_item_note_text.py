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
    "It reads the whole text and writes the whole text back without checking that it is unchanged,",
    "so another note, an `item ask` or a manual edit of the item's text made between that read and the write is lost,",
    "in the files store and in YouTrack alike.",
)


def test_the_item_note_section_holds_every_pinned_sentence():
    section = _section()
    for sentence in PINNED:
        assert sentence in section, sentence


def test_the_item_note_limit_is_the_engine_limit():
    from ccpr.engine import itemflow

    assert itemflow.MAX_TEXT_LENGTH == 2000
