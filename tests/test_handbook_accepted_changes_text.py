"""The handbook bullet about changes that another run's passed gate accepted, each sentence pinned as
written; the behaviour behind each is tested in test_engine_gate_accepted_changes.py.
"""

from pathlib import Path

COMMANDS = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"
START = "#### The default `unchanged` check and `may_change`"
END = "### `ccpr decide`"
ACCEPTED = "test_engine_gate_accepted_changes.py"


def _section():
    text = COMMANDS.read_text(encoding="utf-8")
    start = text.index(START)
    return " ".join(text[start : text.index(END, start)].split())


def _says(sentence):
    assert sentence in _section()


def test_the_section_says_a_passed_gate_records_the_accepted_content_in_the_runs_own_file():
    # ACCEPTED::test_the_accepting_run_records_the_content_in_its_own_file_only,
    # ::test_a_deleted_protected_file_is_accepted_the_same_way
    _says(
        "A protected path that a phase changed within its `may_change` is accepted once that run's gate for the "
        "phase has passed: the run records the content in its own run file, a blob id per path and `deleted` for a "
        "removed file."
    )


def test_the_section_says_other_runs_do_not_count_the_accepted_content_and_what_still_fails():
    # ACCEPTED::test_another_runs_unchanged_passes_after_the_accepting_gate_passed,
    # ::test_the_record_of_a_closed_run_still_counts,
    # ::test_a_later_edit_differing_from_the_accepted_content_still_fails,
    # ::test_a_hand_edit_no_gate_accepted_still_fails,
    # ::test_a_run_file_that_does_not_load_accepts_nothing
    _says(
        "The `unchanged` check of every other run, open or closed, does not count that path as changed while its "
        "current content is one of the recorded ones; a later edit with other content, a hand edit and a run file "
        "that does not load still fail."
    )


def test_the_section_says_other_runs_keep_failing_until_the_gate_has_passed():
    # ACCEPTED::test_another_runs_unchanged_fails_until_the_accepting_gate_passed
    _says("Until that gate has passed, the `unchanged` checks of other runs keep failing on the path.")


def test_the_section_says_read_only_does_not_use_the_record():
    # ACCEPTED::test_read_only_ignores_the_record
    _says("The `read-only` check does not use the record.")
