"""Pins section 3.6 of docs/handbook/ending-a-run.md. The behaviour behind each claim is tested in
test_engine_close_item_body.py (and test_engine_sprint_close_both_branches.py for the files provider's commits).
"""

from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "ending-a-run.md"


def _section():
    text = PAGE.read_text(encoding="utf-8")
    start = text.index("### 3.6 What a close writes into the work item body\n")
    end = text.index("## 4. The sprint runner: interruption and stops\n")
    return " ".join(text[start:end].split())


PINNED = (
    "After the item's state is set, a close writes into the body of the bound work item;",
    # test_a_run_without_a_work_item_needs_no_tracker_for_the_note
    "a run without a work item writes nothing, and neither does a `handoff:` outcome.",
    # test_a_close_without_a_mirror_request_leaves_the_body_alone
    "A definition of done that passes (`ccpr gate`) ticks every open acceptance box:",
    "a line whose first non-blank characters are `- [ ]` or `* [ ]` becomes `- [x]` or `* [x]`,",
    "and no other character of the body changes.",  # test_a_passed_dod_ticks_the_boxes_and_notes_the_run_without_a_review_report
    "It then appends the close note as `ccpr item note` does (`- <today>: <text>`,",
    "under a new `## Notes` heading when the last heading is a managed section):",
    # test_the_note_goes_under_a_notes_heading_when_the_body_ends_in_a_managed_section
    "`Closed by run <run id>: definition of done passed; review report docs/reviews/<run id>-review.md.`",
    # test_a_passed_dod_names_the_review_report_when_it_exists
    "The review report clause is left out when that file does not exist in the project.",
    # test_a_passed_dod_ticks_the_boxes_and_notes_the_run_without_a_review_report
    "`decide ... pass-with-conditions` on the definition of done sets the item `done` but ticks no box;",
    "its note reads `Closed by run <run id>: pass-with-conditions; items <ids>.`",
    # test_pass_with_conditions_at_dod_scope_ticks_nothing_and_notes_the_linked_items
    "Abort, abandon and an `end:` outcome tick no box and append `Run <run id> ended: <result>.`,",
    # test_abort_through_a_gate_decision_ticks_nothing_and_notes_the_end, test_abandon_ticks_nothing_and_notes_the_end
    "whether or not the item was `in-progress`.",  # test_the_ended_note_is_written_although_the_item_is_not_in_progress
    "Only a passed definition of done ticks boxes.",
    # test_closing_without_ticking_appends_the_note_and_leaves_every_box, test_pass_with_conditions_at_dod_scope_ticks_nothing_and_notes_the_linked_items
    "If writing the body fails, the run is closed anyway and the error says",
    "`closed, but writing the close note into work item`",
    "and names `ccpr item note <id> '<note>'` to run from the main session or a human terminal;",
    # test_a_failed_body_write_closes_the_run_and_names_the_way_out
    "when boxes were due, it also says to tick the acceptance boxes by hand.",
    # test_a_failed_body_write_without_ticking_does_not_mention_boxes
    "With the `files` provider the state and the body are two commits.",
    # test_with_the_files_provider_the_item_is_open_on_the_base_after_abort_and_abandon
)


def test_the_close_note_section_holds_every_pinned_sentence():
    section = _section()
    for sentence in PINNED:
        assert " ".join(sentence.split()) in section, sentence
