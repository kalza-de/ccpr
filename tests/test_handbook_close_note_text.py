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
    "a run without a work item writes nothing, and neither does a `handoff:` outcome.",
    # test_a_run_without_a_work_item_needs_no_tracker_for_the_note, test_a_close_without_a_mirror_request_leaves_the_body_alone
    "A definition of done that passes (`ccpr gate`) ticks every open acceptance box:",
    "a line whose first non-blank characters are `- [ ]` or `* [ ]` becomes `- [x]` or `* [x]`,",
    "and no other character of the body changes.",  # test_a_passed_dod_ticks_the_boxes_and_notes_the_run_without_a_review_report
    "It then appends the close note as `ccpr item note` does (`- <today>: <text>`,",
    "under a new `## Notes` heading when the last heading is a managed section):",
    # test_the_note_goes_under_a_notes_heading_when_the_body_ends_in_a_managed_section
    "`Closed by run <run id>: definition of done passed; review report .ccpr-docs/reviews/<run id>-review.md.`",
    # test_a_passed_dod_names_the_review_report_when_it_exists
    "The review report clause is left out when that file does not exist in the project.",
    # test_a_passed_dod_ticks_the_boxes_and_notes_the_run_without_a_review_report
    "The item is read again before that write, as `ccpr item note` does, up to three attempts:",
    "if its body changed in the meantime, the ticking and the note are built from the fresh text,",
    "so a concurrent edit stays,",  # test_a_concurrent_edit_during_the_close_note_survives_together_with_the_note
    "and a box added concurrently is ticked as well.",  # test_a_box_added_concurrently_during_the_close_note_is_ticked_with_the_others
    "A change that lands after the last read and before the write can still be lost.",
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
    "when boxes were due, it also says to tick the acceptance boxes by hand:",
    # test_a_failed_body_write_without_ticking_does_not_mention_boxes
    "no command ticks them, so edit the body and run `ccpr item set <id> --body-file <file>`.",
    # test_a_body_that_keeps_changing_closes_the_run_and_the_error_has_the_way_out_but_no_retry[True]
    "When the body changed on every attempt, the error says `someone edited the item at the same time`",
    "and to run `ccpr item note <id> '<note>'` again;",
    # test_the_item_note_command_of_a_kept_changing_close_note_runs_through_the_cli_and_lands_the_note
    "for any other failure it says to fix the cause first.",
    # test_a_close_note_that_fails_for_another_reason_still_says_to_fix_the_cause
    "With the `files` provider the state and the body are two commits.",
    # test_with_the_files_provider_the_item_is_open_on_the_base_after_abort_and_abandon
    "The match is line based, so it ticks such lines in every section and inside code fences.",
    # test_a_passed_dod_ticks_the_boxes_and_notes_the_run_without_a_review_report
    "If setting the item's state fails, the run is closed as well and the error says `closed, but updating work item`",
    "(`closed, but the commit of work item` when the files provider's commit failed).",
    # test_a_failed_item_commit_says_the_commit_failed_and_names_the_item_set_way_out
    "It names, in this order, `ccpr item set <id> --state <state>`,",
    "then `ccpr item note <id> '<note>'` with the exact close note this close would have written,",
    # test_a_passed_dod_whose_mirror_fails_names_state_note_and_ticking, test_an_abort_whose_mirror_fails_names_state_and_note_but_no_ticking
    "and, only after a passed definition of done, that the acceptance boxes are to be ticked by hand:",
    "no command ticks them, so edit the body and run `ccpr item set <id> --body-file <file>`.",
    # test_a_passed_dod_whose_mirror_fails_names_state_note_and_ticking (ticking), test_an_abort_whose_mirror_fails_names_state_and_note_but_no_ticking (none)
    "A `pass-with-conditions` whose state mirror fails says the same and offers no gate retry, because the run is closed.",
    # test_pass_with_conditions_whose_mirror_fails_says_the_run_is_closed_and_offers_no_gate_retry
    "A close of a `files` provider item whose file has a dangling reference (an unknown `parent`, `milestone`, `sprint` or",
    "`depends_on`) is refused before any write with `the work-item tracker is not reachable/usable: ...`;",
    "the run stays open until the item file is repaired.",
    # test_an_abandon_of_an_item_with_a_dangling_reference_is_refused_before_any_write_and_the_run_stays_open
)


def test_the_error_table_row_for_a_failed_state_mirror_names_the_whole_way_out():
    text = " ".join(PAGE.read_text(encoding="utf-8").split())
    assert (
        "| closed, but updating work item | Fix the tracker, then run what the message names in order: "
        "`ccpr item set <id> --state done` or `open`, then `ccpr item note <id> '<note>'`; "
        "after a passed definition of done also tick the acceptance boxes by hand (3.6) |"
    ) in text
    assert (
        "| closed, but the commit of work item | Fix the cause the message names (e.g. a pre-commit hook), then the "
        "same way out: `ccpr item set <id> --state done` or `open`, then `ccpr item note <id> '<note>'` (3.6) |"
    ) in text
    assert (
        "| closed, but writing the close note into work item | Fix the cause, then `ccpr item note <id> '<note>'` as "
        "the message says; if it says someone edited the item at the same time, run that command again (3.6) |"
    ) in text
    assert (
        "| the work-item tracker is not reachable/usable | The run is still open: repair the item file "
        "(a dangling reference), then repeat the command (3.6) |"
    ) in text


def test_the_close_note_section_holds_every_pinned_sentence():
    section = _section()
    for sentence in PINNED:
        assert " ".join(sentence.split()) in section, sentence
