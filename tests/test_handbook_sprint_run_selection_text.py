"""The handbook sentences about which run `ccpr sprint run` takes, each pinned as written. The behaviour
behind each is tested where the comment under the sentence says (all in test_cli_sprint_run.py).
"""

from pathlib import Path

from _text_pins import find_block

REPO_ROOT = Path(__file__).resolve().parent.parent
COMMANDS = REPO_ROOT / "docs" / "handbook" / "commands.md"
ENDING_A_RUN = REPO_ROOT / "docs" / "handbook" / "ending-a-run.md"

SELECTION_PARAGRAPH_START = "Without `--run`, the runner takes the only open run that has a sprint, however"


def _selection_paragraph():
    return find_block(COMMANDS, SELECTION_PARAGRAPH_START)


def _row(path, start):
    rows = [line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith(start)]
    assert len(rows) == 1, start
    return rows[0]


def test_without_run_the_only_open_run_with_a_sprint_is_taken_whatever_else_is_open():
    # ::test_the_only_open_run_with_a_sprint_is_run_although_other_runs_are_open;
    # ::test_a_run_file_that_does_not_load_does_not_stop_the_only_run_with_a_sprint
    assert (
        "Without `--run`, the runner takes the only open run that has a sprint, however many other runs are open."
    ) in _selection_paragraph()


def test_a_session_binding_plays_no_role_and_the_runner_binds_nothing_for_its_own_session():
    # ::test_a_session_bound_to_the_run_without_a_sprint_does_not_steer_the_choice_and_stays_bound;
    # ::test_an_unbound_session_gets_no_binding_from_the_runner
    assert (
        "A session binding plays no role, and the runner writes no binding for the session it was started from."
    ) in _selection_paragraph()


def test_several_runs_with_a_sprint_are_refused_with_exit_2_naming_them():
    # ::test_two_open_runs_with_a_sprint_are_refused_naming_both_and_nothing_is_started
    assert (
        "With several open runs that have a sprint it refuses with exit `2`, naming them, and you pass `--run <id>`."
    ) in _selection_paragraph()


def test_open_runs_without_a_sprint_are_refused_with_exit_1_naming_them_and_unloadable_files():
    # ::test_open_runs_without_a_sprint_are_refused_naming_them_with_exit_1;
    # ::test_open_runs_without_a_sprint_and_a_run_file_that_does_not_load_name_the_file_too
    assert (
        "With several open runs but none with a sprint it refuses with exit `1`, naming the open runs and saying to "
        "run `ccpr sprint start` first or to pass `--run <id>`; a run file that does not load is named in the same "
        "message."
    ) in _selection_paragraph()


def test_a_single_open_run_without_a_sprint_is_refused_as_before():
    # ::test_a_single_open_run_without_a_sprint_gets_the_refusal_of_a_run_without_a_sprint;
    # test_cli_engine_versions.py::test_a_run_affecting_command_is_refused_with_exit_4_before_anything_is_written
    assert "With a single open run that has no sprint, that run is refused as before." in _selection_paragraph()


def test_without_an_open_run_the_refusal_is_the_one_of_every_run_command():
    # ::test_without_an_open_run_the_refusal_is_the_one_of_every_run_command;
    # ::test_without_an_open_run_a_run_file_that_does_not_load_is_named_with_exit_1
    assert (
        "With no open run it refuses as every run command does: exit `3`, or exit `1` naming a run file that does "
        "not load."
    ) in _selection_paragraph()


def test_run_flag_wins():
    # ::test_run_flag_picks_one_of_two_runs_with_a_sprint;
    # ::test_run_flag_naming_the_run_without_a_sprint_wins_over_the_run_that_has_one
    assert (
        "`--run` wins: the run it names is taken, and one without a sprint is refused as before."
    ) in _selection_paragraph()


def test_the_exit_code_table_names_the_sprint_run_case_of_exit_2():
    # ::test_two_open_runs_with_a_sprint_are_refused_naming_both_and_nothing_is_started
    row = _row(COMMANDS, "| `2` | Usage error")
    assert "several open runs and no `--run` (for `sprint run`: several open runs that have a sprint)," in row


def test_the_error_table_names_the_sprint_run_refusal_and_its_way_out():
    # ::test_two_open_runs_with_a_sprint_are_refused_naming_both_and_nothing_is_started
    row = _row(ENDING_A_RUN, "| several open runs have a sprint |")
    assert row == "| several open runs have a sprint | `--run <id>` (`ccpr sprint run` only) |"
