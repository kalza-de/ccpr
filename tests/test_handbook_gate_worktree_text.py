"""The handbook sentences about gate criteria of a run in a worktree, each pinned as written. The
behaviour behind each is tested where the comment above the sentence says.
"""

from pathlib import Path

COMMANDS = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"
START = "#### Gate criteria of a run in a worktree"
END = "#### The default `unchanged` check and `may_change`"


def _section():
    text = COMMANDS.read_text(encoding="utf-8")
    start = text.index(START)
    return " ".join(text[start : text.index(END, start)].split())


def _says(sentence):
    assert sentence in _section()


def test_the_section_says_each_criterion_looks_at_the_tree_its_subject_lives_in():
    # the rows below; the section's lead sentence only introduces them
    _says(
        "In a run that builds in a worktree (see [`ccpr runs start`](#ccpr-runs-start)), each gate criterion looks "
        "at the tree its subject lives in:"
    )


def test_the_section_says_read_only_and_unchanged_compare_both_trees_each_against_its_own_base():
    # test_engine_gate_worktree.py: test_read_only_fails_on_a_write_into_the_main_checkout_and_names_the_tree,
    # ::test_read_only_fails_on_a_write_into_the_worktree_and_names_the_tree, ::test_read_only_yields_one_result_for_a_worktree_run,
    # ::test_unchanged_fails_on_a_write_into_the_main_checkout_and_names_the_tree,
    # ::test_unchanged_fails_on_a_write_into_the_worktree_and_names_the_tree,
    # ::test_the_default_unchanged_of_a_phase_with_a_team_fails_on_a_protected_path_in_either_tree,
    # ::test_the_dod_unchanged_is_measured_in_both_trees_from_the_run_start,
    # ::test_unchanged_measures_the_worktree_from_the_phase_it_began_in_not_from_the_run_start
    _says(
        "`read-only` and `unchanged` (the declared ones, the default `unchanged` check and the ones of the "
        "definition of done) compare the main checkout and the worktree, each against its own base, and give one result."
    )


def test_the_section_says_a_change_fails_and_names_the_paths_with_their_tree():
    # test_engine_gate_worktree.py::test_read_only_names_the_paths_of_both_trees_when_both_changed and the
    # two single-tree read-only and unchanged tests above
    _says(
        "When either tree changed, the result is `fail` and its detail names the changed paths with the tree they "
        "are in, `main checkout` or `worktree`."
    )


def test_the_section_says_a_missing_base_or_failed_comparison_is_an_error_naming_the_tree():
    # test_engine_gate_worktree.py::test_read_only_fails_closed_when_the_worktree_base_is_missing,
    # ::test_read_only_fails_closed_when_git_cannot_compare_the_worktree,
    # ::test_read_only_fails_closed_when_git_cannot_compare_the_main_checkout,
    # ::test_an_error_in_one_tree_wins_over_a_change_in_the_other,
    # ::test_the_dod_unchanged_fails_closed_when_the_worktree_run_base_is_missing
    _says(
        "If either comparison cannot be made, or the run has no base recorded for its worktree (it was started "
        "before the run recorded one), the result is an `error`, never a `pass`, and the detail names the tree."
    )


def test_the_section_says_commands_run_in_the_worktree_and_are_read_from_the_main_checkout():
    # test_engine_gate_worktree.py::test_a_phase_exit_command_runs_in_the_worktree,
    # ::test_the_dod_command_runs_in_the_worktree (the command line comes from the config the test passes in)
    _says(
        "`command` criteria (tests and lint, in the phase exits and in the definition of done) run in the worktree; "
        "the command line is still read from `ccpr.config.yml` in the main checkout."
    )


def test_the_section_says_tests_lint_and_setup_must_leave_only_git_ignored_output_or_the_dod_fails_landed():
    # test_cli_bugfix_worktree_run.py::test_output_of_the_tests_command_that_git_does_not_ignore_fails_the_dod_by_landed,
    # ::test_output_of_the_tests_command_that_git_ignores_leaves_the_dod_passing (`lint` and `commands.setup` go
    # through the same `landed` check of an uncommitted file; see test_engine_gate_landed.py)
    _says(
        "`tests`, `lint` and `commands.setup` must leave only git-ignored output in the worktree, or the definition of "
        "done fails `landed`."
    )


def test_the_section_says_artifacts_are_looked_up_in_the_main_checkout():
    # test_engine_gate_worktree.py::test_an_artifact_is_looked_up_in_the_main_checkout
    _says("`artifact` paths are looked up in the main checkout.")


def test_the_section_says_a_run_without_a_worktree_is_judged_as_before():
    # test_engine_gate_worktree.py::test_read_only_of_a_run_without_a_worktree_is_judged_as_before,
    # ::test_unchanged_of_a_run_without_a_worktree_is_judged_as_before,
    # ::test_a_command_of_a_run_without_a_worktree_runs_in_the_main_checkout
    _says("A run without a worktree is judged as before.")


def test_the_section_says_when_the_worktree_bases_are_recorded_where_they_are_kept_and_where_they_are_not():
    # test_engine_run_worktree_bases.py::test_start_records_the_worktrees_content_tree_after_its_setup_as_both_bases,
    # ::test_gate_passed_into_the_next_phase_records_the_worktrees_fresh_iteration_base_only,
    # ::test_the_next_iteration_records_the_worktrees_fresh_iteration_base_only,
    # ::test_start_keeps_the_worktree_bases_reachable_until_the_run_closes,
    # ::test_the_next_phases_worktree_base_survives_a_pruning_gc,
    # ::test_the_run_file_of_a_worktree_run_names_both_worktree_bases,
    # ::test_start_of_a_run_without_a_worktree_records_no_worktree_bases_and_writes_none
    _says(
        "The run records the content tree of its worktree as it records the main checkout's: when the run starts "
        "(after the setup) and when each phase or iteration begins. They are kept reachable under "
        "`refs/ccpr/baselines/<run>/` like the other trees, and the run file holds them as "
        "`worktree_iteration_content_base` and `worktree_run_content_base`, left out for any other run."
    )


def test_the_section_says_where_the_worktree_bases_are_not_shown():
    # test_cli_runs_worktree.py::test_runs_start_and_runs_print_no_worktree_base_keys_though_the_run_file_holds_them,
    # ::test_status_prints_no_worktree_base_keys_or_lines;
    # test_cli_run_json_worktree_key.py::test_a_run_in_a_worktree_prints_no_worktree_base_keys (runs bind, sprint start)
    _says(
        "Neither base is shown in the `--json` output of `ccpr runs`, `ccpr runs start`, `ccpr runs bind` and "
        "`ccpr sprint start`, nor by `ccpr status`."
    )
