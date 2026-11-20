"""The handbook sentences about the file a `command` criterion keeps its whole output in
(docs/handbook/storage.md, local-only table; docs/handbook/commands.md, `ccpr gate`). The behaviour is pinned in
test_engine_gate_command_output_file.py.
"""

from pathlib import Path

HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook"
ROW_START = "| `<git common dir>/ccpr/gate/<run id>/<criterion id>.log` |"
BULLET_START = "- A `command` criterion keeps the whole output of its command in a local-only file"


def _row():
    text = (HANDBOOK / "storage.md").read_text(encoding="utf-8")
    return " ".join(text[text.index(ROW_START) :].split("\n")[0].split())


def _bullet():
    text = (HANDBOOK / "commands.md").read_text(encoding="utf-8")
    return " ".join(text[text.index(BULLET_START) :].split("\n- ")[0].split())


def test_the_row_names_the_file_under_the_run_directory_of_the_git_common_dir():
    # ::test_a_failing_criterion_names_the_file_under_the_run_directory_of_the_common_git_dir
    assert _row().startswith(ROW_START)


def test_the_row_says_the_file_holds_the_whole_output_of_the_last_run_of_one_command_criterion_stdout_then_stderr():
    # test_engine_gate_command_output_file.py::test_the_command_outcome_carries_the_whole_output_next_to_the_tail
    assert "The whole output of the last run of one `command` criterion in that run (stdout, then stderr)." in _row()


def test_the_row_says_unsafe_characters_of_the_criterion_id_become_underscores():
    # ::test_a_criterion_id_with_brackets_and_a_colon_maps_to_a_sanitised_file_name
    assert (
        "Characters of the criterion id outside `A-Z a-z 0-9 . _ -` become `_`, so `exit[0]` is `exit_0_.log`."
        in _row()
    )


def test_the_row_says_gate_and_gate_manual_write_it():
    assert "| `ccpr gate` and `ccpr gate-manual`:" in _row()


def test_the_row_says_each_evaluation_overwrites_it():
    # ::test_a_second_evaluation_overwrites_the_file
    assert "overwritten on each evaluation of the criterion." in _row()


def test_the_row_says_it_is_never_committed_and_stays_when_the_run_closes():
    # ::test_the_files_stay_when_the_run_closes; never committed: it lies under the git directory
    assert "Never committed, and not removed when the run closes." in _row()


def test_the_bullet_says_the_whole_output_goes_to_a_local_only_file_the_detail_names():
    # ::test_the_file_named_in_the_detail_holds_a_traceback_that_the_tail_cut_off
    assert "and its detail names it:" in _bullet()


def test_the_bullet_says_the_detail_is_the_exit_code_the_file_line_and_the_last_4000_characters():
    # ::test_the_detail_keeps_the_end_of_the_output_after_the_file_line, ::test_a_passing_criterion_names_the_file_too
    assert "`exit <code>`, then `full output: <path>`, then the last 4000 characters of the output." in _bullet()


def test_the_bullet_says_a_failed_write_keeps_the_status_and_changes_the_second_line():
    # ::test_a_failing_file_write_keeps_the_status_and_says_the_output_was_not_kept
    assert (
        "If the file cannot be written, the status stays as it is and the second line reads "
        "`full output not kept: <reason>`." in _bullet()
    )


def test_the_row_says_the_file_is_readable_only_by_its_owner():
    # test_engine_gate_command_output_file.py::test_the_file_is_readable_only_by_its_owner
    assert "Readable only by its owner (mode `0600`, POSIX)." in _row()
