"""The handbook and ADR sentences about landing, closing and abandoning a run in a worktree, each pinned as
written to the behaviour that makes it true (the tests named beside it). `test_nothing_but_the_pinned_sentences_remains`
strips every pinned sentence from each changed paragraph and expects nothing but markup to be left;
`test_every_named_behaviour_test_exists` keeps the references honest.
"""

import re
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
DOCS = TESTS.parent / "docs"
COMMANDS = DOCS / "handbook" / "commands.md"
ENDING = DOCS / "handbook" / "ending-a-run.md"
ADR = DOCS / "adr" / "0013-one-worktree-per-run.md"

LAND = "test_cli_runs_land.py"
CLOSE = "test_cli_gate_close_worktree.py"
ABANDON = "test_cli_runs_abandon_worktree.py"
NOT_DONE = "test_cli_close_worktree_without_done.py"
MIRROR = "test_cli_close_worktree_mirror_failure.py"
GATE = "test_engine_gate_landed.py"
PHASE = "test_cli_landing_phase.py"
MOVED = (
    f"{CLOSE}::test_a_dod_whose_integration_branch_moved_after_the_landing_fails_naming_the_way_out_and_lands_after_it"
)
MERGED = f"{LAND}::test_land_merges_a_moved_integration_branch_with_a_merge_commit_in_the_worktree"


def _flat(path, start, end):
    text = path.read_text(encoding="utf-8").replace("\n   > ", "\n")
    begin = text.index(start)
    return " ".join(text[begin : text.index(end, begin)].split())


# (file, section start, section end) -> [(sentence, behaviour tests joined by " + ")]
SECTIONS = {}

SECTIONS["land"] = (
    COMMANDS,
    "### `ccpr runs land`\n",
    "### `ccpr runs abandon`\n",
    [
        ("### `ccpr runs land`", None),
        (
            "``` ccpr runs land [--project <dir>] [--run <run-id>] [--json] ```",
            f"{LAND}::test_land_prints_one_line_per_fact",
        ),
        (
            "Prepares the landing of a run that builds in a worktree (see [`ccpr runs start`](#ccpr-runs-start)): it brings "
            "the integration branch, the branch checked out in the main checkout, into the run branch `run/<run id>` inside "
            "the worktree.",
            MERGED,
        ),
        (
            "It writes only into the worktree and the git directory.",
            f"{LAND}::test_land_merges_a_moved_integration_branch_with_a_merge_commit_in_the_worktree"
            f" + {LAND}::test_land_with_a_conflict_leaves_the_merge_open_lists_the_files_and_exits_one",
        ),
        (
            "Like every writing command it is refused while git is busy in the main checkout.",
            f"{LAND}::test_land_is_refused_while_git_is_busy_in_the_main_checkout",
        ),
        (
            "- When the integration branch has a change outside `.ccpr-state/` that the run branch lacks, it runs `git merge "
            "--no-ff` of the integration branch in the worktree, with the message `Merge branch '<integration branch>' into "
            "run/<run id>`.",
            MERGED,
        ),
        (
            "- For a run whose sprint lives in its worktree the same happens with `sprint/<name>` in the sprint worktree: it "
            "brings the base branch into the sprint branch, with the message `Merge branch '<base>' into sprint/<name>`, "
            "and the output names that worktree. `close-stories` runs it for the sprint.",
            "test_engine_sprint_landing.py::test_land_merges_the_base_branch_into_the_sprint_branch_in_the_sprint_worktree"
            " + test_cli_sprint_worktree_range.py::test_ccpr_runs_land_prints_the_sprint_worktree_and_the_merge_in_plain_text",
        ),
        (
            "Otherwise it merges nothing, because the engine's own state commits on the integration branch need no merge.",
            f"{LAND}::test_land_does_not_merge_when_the_integration_branch_moved_only_in_the_engine_state",
        ),
        (
            "- It refuses with exit `1` and changes nothing: a closed run, a review range that "
            "cannot be determined (the message is the `review_range_error` of [`ccpr status`](#ccpr-status), with its way "
            "out), a worktree directory that is missing, a worktree that does not have `run/<run id>` checked out (the message "
            "names `git switch`), a merge already in progress in the worktree, uncommitted changes in "
            "the worktree (the agents' memory under `.claude/agent-memory/` does not count) and protected paths in the "
            "branch diff.",
            f"{LAND}::test_land_refuses_a_closed_run"
            f" + {LAND}::test_land_gives_the_same_reason_as_status_when_the_range_cannot_be_determined"
            f" + {LAND}::test_land_names_the_way_out_when_the_worktree_directory_is_missing_and_it_works"
            f" + {LAND}::test_land_refuses_a_worktree_that_does_not_have_the_run_branch_checked_out_and_the_way_out_works"
            f" + {LAND}::test_land_while_a_merge_is_in_progress_names_how_to_finish_or_give_it_up"
            f" + {LAND}::test_land_refuses_a_dirty_worktree_and_committing_is_the_way_out"
            f" + {LAND}::test_land_ignores_the_agent_memory_in_the_worktree_when_it_asks_about_uncommitted_changes"
            f" + {LAND}::test_land_refuses_a_protected_path_before_it_merges_anything",
        ),
        (
            "- A run without a worktree, such as one started before its recipe set `worktree: true`, has nothing to land: the "
            "command exits `0`, changes nothing and prints `nothing to land: run <run id> has no worktree`;",
            f"{LAND}::test_land_of_a_run_without_a_worktree_succeeds_changes_nothing_and_says_there_is_nothing_to_land",
        ),
        (
            "`--json` prints `merged` false, with `worktree`, `branch` and `integration_branch` set to `null`.",
            f"{LAND}::test_land_of_a_run_without_a_worktree_reports_merged_false_in_json",
        ),
        (
            "Each message names the way out.",
            f"{LAND}::test_land_names_the_way_out_when_the_worktree_directory_is_missing_and_it_works"
            f" + {LAND}::test_land_refuses_when_the_main_checkout_is_on_a_detached_head_and_the_way_out_works"
            f" + {LAND}::test_land_while_a_merge_is_in_progress_names_how_to_finish_or_give_it_up"
            f" + {LAND}::test_land_refuses_a_dirty_worktree_and_committing_is_the_way_out"
            f" + {LAND}::test_land_refuses_a_branch_that_changes_a_protected_path_naming_commit_and_path",
        ),
        (
            "- The branch diff may change nothing under `.ccpr-state/`, under `.claude/` apart from `.claude/agent-memory/`, "
            "under `.ccpr-custom/` and not `ccpr.config.yml`, neither in a commit (a subject `chore(ccpr): ...` is no "
            "excuse, because the engine never commits on a run branch; a rename lists both its old and its new path) nor in "
            "the resolution of a merge; the message lists each `<short sha> <path>`.",
            f"{LAND}::test_land_refuses_a_branch_that_changes_a_protected_path_naming_commit_and_path"
            f" + {LAND}::test_land_lets_a_change_under_the_agent_memory_pass"
            f" + {LAND}::test_land_lists_every_protected_commit_and_path"
            f" + {LAND}::test_land_refuses_a_commit_with_an_engine_subject_on_the_run_branch"
            f" + {LAND}::test_land_refuses_a_rename_out_of_a_protected_directory_naming_the_old_path"
            f" + {LAND}::test_land_refuses_a_rename_into_a_protected_directory_naming_the_new_path"
            f" + {LAND}::test_a_conflict_resolution_that_touches_a_protected_path_is_refused_and_its_way_out_works",
        ),
        (
            "- The deny rules that `ccpr init` writes name the paths of the main checkout, so they do not apply to the copies "
            "of `ccpr.config.yml`, `.ccpr-state/runs/`, `.claude/settings.json` and `.claude/settings.local.json` in a run's "
            "worktree;",
            None,  # the live check of Claude Code's deny rules is recorded in the work item IC-315; no test can run it
        ),
        (
            "a change to the tracked ones there is refused at landing, by `ccpr runs land` and by the `landed` criterion.",
            f"{LAND}::test_land_refuses_a_branch_that_changes_a_protected_path_naming_commit_and_path"
            f" + {GATE}::test_landed_fails_for_a_commit_with_an_engine_subject_on_the_run_branch"
            f" + {GATE}::test_landed_fails_for_a_change_under_the_runs_directory_of_the_state_and_ignores_an_ignored_settings_local_file",
        ),
        (
            "`.claude/settings.local.json` is not tracked (`ccpr init` git-ignores it), so it is not part of that check.",
            f"{LAND}::test_land_does_not_see_a_git_ignored_settings_local_file_in_the_worktree"
            f" + {GATE}::test_landed_fails_for_a_change_under_the_runs_directory_of_the_state_and_ignores_an_ignored_settings_local_file"
            " + test_cli_init_tracked_settings_local.py::"
            "test_an_untracked_settings_local_file_still_gets_the_path_and_the_ignore_line",
        ),
        (
            "The check runs again after the merge, and a resolution that touches a protected path is refused with the merge "
            "commit left on the branch; the message names the `git reset --keep` that undoes it when the merge commit is the "
            "tip of the run branch.",
            "test_engine_landing.py::test_a_protected_change_that_only_shows_after_the_merge_is_refused_and_the_merge_stays"
            f" + {LAND}::test_a_conflict_resolution_that_touches_a_protected_path_is_refused_and_its_way_out_works"
            " + test_engine_gate_landed.py::"
            "test_landed_names_reset_keep_for_a_merge_that_touches_a_protected_path_and_the_way_out_clears_it"
            " + test_engine_gate_landed.py::"
            "test_the_reset_keep_way_out_refuses_and_keeps_an_uncommitted_change_to_a_file_it_would_touch",
        ),
        (
            "- A conflict leaves the merge open in the worktree and exits `1`. The message names the conflicting files and "
            "the way out: resolve them there, `git -C <worktree> add <files>`, `git -C <worktree> commit --no-edit`, then run "
            "the command again, or give up with `git -C <worktree> merge --abort`.",
            f"{LAND}::test_land_with_a_conflict_leaves_the_merge_open_lists_the_files_and_exits_one"
            f" + {LAND}::test_the_way_out_of_a_conflict_works_through_the_cli_until_land_exits_zero"
            f" + {LAND}::test_land_while_a_merge_is_in_progress_names_how_to_finish_or_give_it_up",
        ),
        (
            "With `--json` the result is still printed, with `conflicts` filled and `merged` false.",
            f"{LAND}::test_land_with_a_conflict_prints_the_conflicting_files_as_json_too",
        ),
        (
            "- The plain output is the line `worktree: <path>`, then `merged <integration branch> into <run branch>: "
            "<commit>` or `nothing to merge: <integration branch> has no change that <run branch> lacks`.",
            f"{LAND}::test_land_prints_one_line_per_fact",
        ),
        (
            "`--json` prints `run`, `worktree`, `branch`, `integration_branch`, `merged`, `merge_commit` (`null` when nothing "
            "was merged), `conflicts` and `protected` (always empty in a result, because a protected path is refused).",
            f"{LAND}::test_land_with_an_unmoved_integration_branch_merges_nothing"
            f" + {LAND}::test_land_refuses_a_branch_that_changes_a_protected_path_naming_commit_and_path",
        ),
        (
            "A refusal prints nothing on stdout.",
            f"{LAND}::test_a_refused_landing_prints_nothing_on_stdout_in_json_mode_and_the_message_on_stderr",
        ),
    ],
)

SECTIONS["abandon"] = (
    COMMANDS,
    "A run that builds in a worktree has its worktree removed after the close",
    "### `ccpr step done`\n",
    [
        (
            "A run that builds in a worktree has its worktree removed after the close, with `git worktree remove` and no "
            "`--force`: a worktree with uncommitted or untracked files stays, and the output names it with the command that "
            "removes it by hand.",
            f"{ABANDON}::test_abandoning_a_clean_worktree_run_removes_the_worktree_keeps_the_branch_and_names_how_to_delete_it"
            f" + {ABANDON}::test_a_worktree_with_uncommitted_work_stays_and_is_named_with_the_way_to_remove_it",
        ),
        (
            "The branch `run/<run id>` always stays, so built work is not lost, and the output names it with the command "
            "`git branch -D run/<run id>` that deletes it.",
            f"{ABANDON}::test_abandoning_a_clean_worktree_run_removes_the_worktree_keeps_the_branch_and_names_how_to_delete_it",
        ),
        (
            "Nothing is merged.",
            f"{ABANDON}::test_abandoning_a_clean_worktree_run_removes_the_worktree_keeps_the_branch_and_names_how_to_delete_it",
        ),
        (
            "`--json` has `worktree_close` with the fields described under [closing a run in a "
            "worktree](#closing-a-run-in-a-worktree), plus `branch_kept` (`true`) and `delete_branch` (the command).",
            f"{ABANDON}::test_abandoning_a_worktree_run_prints_the_worktree_and_the_branch_as_json",
        ),
        (
            "A run without a worktree prints as before.",
            f"{ABANDON}::test_abandoning_a_run_without_a_worktree_prints_what_it_always_did",
        ),
    ],
)

SECTIONS["gate"] = (
    COMMANDS,
    "- `landed` passes when",
    "- `fresh_head` compares the report",
    [
        (
            "- `landed` passes when the worktree has `run/<run id>` checked out and no uncommitted changes (the agents' memory "
            "under `.claude/agent-memory/` does not count), the integration branch has no change outside `.ccpr-state/` that "
            "the run branch lacks, no merge is in progress in the worktree and the branch diff holds no protected path, the "
            "checks of [`ccpr runs land`](#ccpr-runs-land).",
            f"{GATE}::test_landed_passes_for_a_fresh_run_whose_integration_branch_moved_only_in_the_engine_state"
            f" + {GATE}::test_landed_fails_when_the_worktree_does_not_have_the_run_branch_checked_out_and_the_way_out_works"
            f" + {GATE}::test_landed_fails_on_uncommitted_changes_in_the_worktree_naming_the_paths_and_committing_is_the_way_out"
            f" + {GATE}::test_landed_ignores_a_change_under_the_agent_memory_in_the_worktree"
            f" + {GATE}::test_landed_fails_while_a_merge_is_in_progress_in_the_worktree"
            f" + {GATE}::test_landed_fails_for_a_protected_path_in_the_branch_diff_naming_commit_and_path",
        ),
        (
            "A commit on the integration branch that changes only `.ccpr-state/`, a review report "
            "`.ccpr-docs/reviews/<run>-review.md`, a triage note `.ccpr-docs/bugfix/<run>-triage.md`, a retro "
            "`.ccpr-docs/retros/<run>-<phase>-<n>.md`, a test environment record `.ccpr-docs/test-env/<run>-test-env.md` or the agents' "
            "memory does not count as a change the run branch lacks; any other path in it does.",
            f"{GATE}::test_landed_ignores_a_commit_on_the_integration_branch_that_changes_only_an_output_of_ccpr"
            f" + {GATE}::test_landed_still_fails_for_a_commit_that_changes_a_path_outside_the_list_of_outputs"
            f" + {GATE}::test_landed_fails_for_a_commit_that_changes_an_output_and_a_code_file_together"
            f" + {GATE}::test_landed_fails_for_a_code_commit_after_an_output_commit"
            f" + {GATE}::test_the_dod_passes_when_another_run_commits_its_review_report_on_main_while_the_suite_runs",
        ),
        (
            "Otherwise it fails with the cause and the way out; for a moved integration branch the detail says to run `ccpr "
            "runs land`, then the gate again.",
            f"{GATE}::test_landed_fails_when_the_integration_branch_moved_in_code_and_names_ccpr_runs_land + {MOVED}",
        ),
        (
            "If git cannot tell, the result is an `error`.",
            f"{GATE}::test_landed_is_an_error_never_a_pass_when_git_fails",
        ),
        (
            "It passes for a run without a worktree, with the detail `run <run id> has no worktree, so there is nothing to land`.",
            f"{GATE}::test_landed_passes_for_a_run_without_a_worktree_and_says_there_is_nothing_to_land",
        ),
        (
            "The shipped `landing` phase lists it as an exit criterion, and the definition of done of every run in a "
            "worktree gets it implicitly, with the id `landed` before its declared criteria.",
            f"test_texts_landing_phase.py::test_the_manifest_has_senior_developer_on_the_team_and_a_fresh_code_reviewer_check_of_the_merge_commits"
            f" + {GATE}::test_the_dod_of_a_run_in_a_worktree_gets_landed_before_its_declared_criteria"
            f" + {GATE}::test_the_dod_of_a_run_in_a_worktree_without_declared_criteria_has_landed_alone",
        ),
        (
            "When `landed` does not pass, the `command` criteria of the definition of done are not run: each is recorded as "
            "`fail`, with a detail that starts `not run` and sends to the `landed` result for the way out.",
            f"{GATE}::test_a_failing_landed_comes_first_and_the_command_criteria_are_recorded_without_running"
            f" + {GATE}::test_the_not_run_detail_does_not_send_a_dirty_worktree_to_ccpr_runs_land"
            f" + {GATE}::test_the_not_run_detail_does_not_send_a_wrong_checkout_to_ccpr_runs_land"
            f" + {GATE}::test_a_failing_landed_does_not_stop_a_declared_criterion_that_is_no_command",
        ),
        (
            "When it passed, it is checked once more after the command criteria, and that result is the one recorded.",
            f"{GATE}::test_landed_is_checked_again_after_the_suite_and_fails_for_a_code_commit_made_while_it_ran"
            f" + test_cli_bugfix_worktree_run.py::test_output_of_the_tests_command_that_git_does_not_ignore_fails_the_dod_by_landed",
        ),
        (
            "The definition of done of a run without a worktree is unchanged.",
            f"{GATE}::test_the_dod_of_a_run_without_a_worktree_has_no_landed_criterion",
        ),
        (
            "- In the worktree the default `unchanged` check of a phase does not count a protected path as changed when the "
            "run branch has all the integration branch's changes outside `.ccpr-state/` and the path has the content of the "
            "integration branch, which is what the landing merge brings in.",
            f"{PHASE}::test_a_protected_path_change_a_human_committed_on_main_does_not_fail_unchanged_once_the_landing_merged_it_in"
            " + test_engine_landing.py::test_the_integration_branch_is_not_brought_in_while_it_has_a_code_change_the_run_branch_lacks",
        ),
        (
            "A path that differs from its base and from the integration branch fails, and the main checkout is checked as "
            "before.",
            f"{PHASE}::test_a_protected_path_edit_in_the_worktree_during_the_landing_phase_still_fails_the_gate"
            f" + {PHASE}::test_a_protected_path_edit_in_the_main_checkout_during_the_landing_phase_still_fails_the_gate",
        ),
    ],
)

SECTIONS["closing"] = (
    COMMANDS,
    "#### Closing a run in a worktree\n",
    "#### The default `unchanged` check and `may_change`\n",
    [
        ("#### Closing a run in a worktree", None),
        (
            "A passed definition of done, and `ccpr decide <id> pass-with-conditions` on it, close a run in a worktree in "
            "this order:",
            f"{CLOSE}::test_a_passed_dod_merges_the_run_branch_closes_the_run_and_removes_worktree_and_branch"
            f" + {CLOSE}::test_pass_with_conditions_on_the_dod_merges_closes_and_cleans_up_like_a_pass",
        ),
        (
            "1. `git merge --no-ff` of `run/<run id>` into the integration branch in the main checkout, with the message "
            "`Merge branch 'run/<run id>' into <integration branch>` and the body lines `run: <run id>` and, for a run with a "
            "work item, `work-item: <id>`.",
            f"{CLOSE}::test_a_passed_dod_merges_the_run_branch_closes_the_run_and_removes_worktree_and_branch"
            f" + {CLOSE}::test_the_merge_commit_of_a_run_with_a_work_item_carries_both_trailer_lines",
        ),
        (
            "A branch that is already in the integration branch is not merged.",
            f"{CLOSE}::test_a_run_branch_without_commits_of_its_own_closes_with_nothing_to_merge"
            " + test_engine_landing.py::test_a_run_branch_that_is_already_in_the_integration_branch_has_nothing_to_merge",
        ),
        (
            "If the merge fails it is aborted, the run stays open with no close commit, nothing is recorded and the command "
            "exits `1` naming the cause and the way out: fix it and run `ccpr gate` again, after `ccpr runs land` if the "
            "merge conflicted.",
            f"{CLOSE}::test_a_merge_that_fails_leaves_the_run_open_with_no_close_commit_and_the_gate_works_again_after_the_fix"
            " + test_engine_landing.py::test_merging_the_run_branch_into_a_moved_integration_branch_that_conflicts_is_aborted_and_names_ccpr_runs_land"
            f" + {CLOSE}::test_pass_with_conditions_whose_merge_fails_keeps_the_run_open_and_says_how_to_go_on",
        ),
        (
            "2. The close commit.",
            f"{CLOSE}::test_a_passed_dod_merges_the_run_branch_closes_the_run_and_removes_worktree_and_branch",
        ),
        (
            "3. `git worktree remove` of the worktree, without `--force`.",
            f"{CLOSE}::test_a_worktree_with_uncommitted_files_stays_and_is_named_while_the_merge_and_the_close_stand",
        ),
        (
            "4. `git branch -d run/<run id>`, which deletes only a merged branch.",
            f"{CLOSE}::test_a_branch_that_cannot_be_deleted_is_named_after_the_worktree_went",
        ),
        (
            "A worktree with uncommitted or untracked files (ignored files do not count) stays, and so does a branch that "
            "`-d` refuses.",
            f"{CLOSE}::test_a_worktree_with_uncommitted_files_stays_and_is_named_while_the_merge_and_the_close_stand"
            f" + {CLOSE}::test_ignored_files_in_the_worktree_do_not_keep_it_from_being_removed"
            f" + {CLOSE}::test_a_branch_that_cannot_be_deleted_is_named_after_the_worktree_went",
        ),
        (
            "The output names each with the command that removes it by hand.",
            f"{CLOSE}::test_the_way_out_of_a_left_worktree_works_through_the_cli_from_the_output_text",
        ),
        (
            "A failure after step 1 never undoes the merge.",
            f"{CLOSE}::test_a_worktree_with_uncommitted_files_stays_and_is_named_while_the_merge_and_the_close_stand"
            f" + {CLOSE}::test_a_close_commit_that_fails_after_the_merge_keeps_the_merge_and_the_gate_closes_the_run_on_the_next_call",
        ),
        (
            "A close commit that fails after the merge leaves the run open with the merge in place; the message says so, and "
            "the next `ccpr gate` closes the run without merging again.",
            f"{CLOSE}::test_a_close_commit_that_fails_after_the_merge_keeps_the_merge_and_the_gate_closes_the_run_on_the_next_call",
        ),
        (
            "A failing tracker update after the close does not keep step 3 and 4 from running; its error then also says what "
            "was done to the branch and the worktree.",
            f"{CLOSE}::test_a_failed_tracker_mirror_still_cleans_up_the_worktree_and_names_what_was_done",
        ),
        (
            "The plain output of `ccpr gate` and `ccpr decide` has one line per fact: `merged run/<run id> into "
            "<integration branch> (<commit>)` or `nothing to merge: ...`, `removed worktree <path>`, `deleted branch "
            "run/<run id>` and `left <what> -- remove it by hand: <how>`.",
            f"{CLOSE}::test_the_plain_output_of_a_close_names_what_was_merged_removed_and_deleted"
            f" + {CLOSE}::test_pass_with_conditions_prints_what_was_merged_removed_and_deleted_in_plain_text"
            f" + {CLOSE}::test_the_way_out_of_a_left_worktree_works_through_the_cli_from_the_output_text",
        ),
        (
            "`--json` has `worktree_close` with `branch`, `worktree`, `integration_branch`, `merge_commit` (`null` when "
            "nothing was merged), `worktree_removed`, `branch_deleted` and `left` (each with `what` and `how`).",
            f"{CLOSE}::test_a_passed_dod_merges_the_run_branch_closes_the_run_and_removes_worktree_and_branch"
            f" + {CLOSE}::test_pass_with_conditions_on_the_dod_merges_closes_and_cleans_up_like_a_pass"
            f" + {CLOSE}::test_a_worktree_with_uncommitted_files_stays_and_is_named_while_the_merge_and_the_close_stand",
        ),
        (
            "The key is left out for a run without a worktree.",
            f"{CLOSE}::test_the_json_of_a_gate_of_a_run_without_a_worktree_has_no_worktree_close_key",
        ),
        (
            "`ccpr decide <id> abort` and a passed phase gate with an ending outcome (`end:`, `handoff:`) close a run in a "
            "worktree like [`ccpr runs abandon`](#ccpr-runs-abandon): nothing is merged, the worktree is removed without "
            "`--force`, so one with uncommitted work stays and is named, and the branch `run/<run id>` stays.",
            f"{NOT_DONE}::test_an_abort_decision_prints_what_was_removed_and_kept_and_the_way_out_works"
            f" + {NOT_DONE}::test_an_end_outcome_leaves_a_worktree_with_uncommitted_work_and_names_the_way_to_remove_it"
            f" + {NOT_DONE}::test_a_handoff_outcome_removes_the_worktree_keeps_the_branch_and_names_how_to_delete_it",
        ),
        (
            "The plain output of `ccpr decide` and `ccpr gate` then ends with `removed worktree <path>` or `left <what> -- "
            "remove it by hand: <how>`, and `kept branch run/<run id> -- delete it with <command>`;",
            f"{NOT_DONE}::test_an_abort_decision_prints_what_was_removed_and_kept_and_the_way_out_works"
            f" + {NOT_DONE}::test_an_end_outcome_prints_what_was_removed_and_kept_and_the_way_out_works"
            f" + {NOT_DONE}::test_an_abort_decision_leaves_a_worktree_with_uncommitted_work_and_names_the_way_to_remove_it",
        ),
        (
            "`--json` has the same `worktree_close` with `branch_kept` (`true`) and `delete_branch`.",
            f"{NOT_DONE}::test_an_abort_decision_removes_the_worktree_keeps_the_branch_and_names_how_to_delete_it_as_json"
            f" + {NOT_DONE}::test_an_end_outcome_removes_the_worktree_keeps_the_branch_and_names_how_to_delete_it_as_json",
        ),
        (
            "A run without a worktree prints as before.",
            f"{NOT_DONE}::test_an_abort_decision_of_a_run_without_a_worktree_prints_what_it_always_did"
            f" + {NOT_DONE}::test_a_run_without_a_worktree_that_ends_by_an_outcome_prints_what_it_always_did",
        ),
        (
            "If the tracker update fails after such a close, the worktree is still cleaned up and the error says what was "
            "done to the worktree and the branch.",
            f"{MIRROR}::test_a_failed_tracker_mirror_still_removes_the_clean_worktree_and_names_the_kept_branch"
            f" + {MIRROR}::test_a_failed_tracker_mirror_leaves_a_dirty_worktree_and_names_the_way_to_remove_it",
        ),
    ],
)

SECTIONS["ending"] = (
    ENDING,
    "### 3.1.1 A run in a worktree\n",
    "### 3.2 When abort is offered\n",
    [
        ("### 3.1.1 A run in a worktree", None),
        (
            "- A passed definition of done merges `run/<run id>` into the integration branch before the close commit, then "
            "removes the worktree and deletes the branch.",
            f"{CLOSE}::test_a_passed_dod_merges_the_run_branch_closes_the_run_and_removes_worktree_and_branch",
        ),
        (
            "A merge that fails leaves the run open and the merge aborted.",
            f"{CLOSE}::test_a_merge_that_fails_leaves_the_run_open_with_no_close_commit_and_the_gate_works_again_after_the_fix",
        ),
        (
            "A worktree or branch that cannot be removed stays and is named; the merge is never undone.",
            f"{CLOSE}::test_a_worktree_with_uncommitted_files_stays_and_is_named_while_the_merge_and_the_close_stand"
            f" + {CLOSE}::test_a_branch_that_cannot_be_deleted_is_named_after_the_worktree_went",
        ),
        ("Details and the output: [commands](commands.md#closing-a-run-in-a-worktree).", None),
        (
            "- `ccpr runs abandon` removes the worktree unless it holds uncommitted work and always keeps `run/<run id>`; the "
            "output names the branch and the command that deletes it.",
            f"{ABANDON}::test_abandoning_a_clean_worktree_run_removes_the_worktree_keeps_the_branch_and_names_how_to_delete_it"
            f" + {ABANDON}::test_a_worktree_with_uncommitted_work_stays_and_is_named_with_the_way_to_remove_it",
        ),
        (
            "- `ccpr decide ... abort` and an ending outcome (`end:`, `handoff:`) close a run in a worktree like `ccpr runs "
            "abandon`: the worktree is removed unless it holds uncommitted work, `run/<run id>` is kept and the output names "
            "the command that deletes it.",
            f"{NOT_DONE}::test_an_abort_decision_prints_what_was_removed_and_kept_and_the_way_out_works"
            f" + {NOT_DONE}::test_an_abort_decision_leaves_a_worktree_with_uncommitted_work_and_names_the_way_to_remove_it"
            f" + {NOT_DONE}::test_an_end_outcome_prints_what_was_removed_and_kept_and_the_way_out_works"
            f" + {NOT_DONE}::test_a_handoff_outcome_prints_what_was_removed_and_kept_in_plain_text",
        ),
    ],
)

SECTIONS["adr"] = (
    ADR,
    "**Note 13.11.2026 (IC-314):**",
    "Merging first and testing on `main` was rejected",
    [
        (
            "**Note 13.11.2026 (IC-314):** the order when the definition of done passes is the merge of `run/<run-id>` into "
            "`main`, then the close commit, then `git worktree remove` without `--force`, then `git branch -d`.",
            f"{CLOSE}::test_a_passed_dod_merges_the_run_branch_closes_the_run_and_removes_worktree_and_branch",
        ),
        (
            "A failure after the merge never undoes it.",
            f"{CLOSE}::test_a_worktree_with_uncommitted_files_stays_and_is_named_while_the_merge_and_the_close_stand",
        ),
        (
            "A run in a worktree also needs the criterion `landed`, which fails while `main` has a change outside "
            "`.ccpr-state` that the run branch lacks, so a landing that happened before `main` moved again is done again.",
            f"{MOVED}",
        ),
    ],
)

TABLE_CELLS = [
    (
        COMMANDS,
        "`runs start\\|bind\\|select\\|land`",
        None,  # who may run what is a request in the texts, not enforced (see the table's own lead sentence)
    ),
    (
        ENDING,
        "(a run in a worktree is merged first, 3.1.1)",
        f"{CLOSE}::test_a_passed_dod_merges_the_run_branch_closes_the_run_and_removes_worktree_and_branch",
    ),
    (
        ENDING,
        "a run in a worktree loses its worktree and keeps its branch, 3.1.1",
        f"{ABANDON}::test_abandoning_a_clean_worktree_run_removes_the_worktree_keeps_the_branch_and_names_how_to_delete_it",
    ),
]


def _all_pins():
    return [(name, sentence, refs) for name, (*_rest, pins) in SECTIONS.items() for sentence, refs in pins]


@pytest.mark.parametrize("name, sentence, _refs", _all_pins(), ids=[f"{n}:{s[:32]}" for n, s, _r in _all_pins()])
def test_the_text_says(name, sentence, _refs):
    path, start, end, _pins = SECTIONS[name]
    assert sentence in _flat(path, start, end)


@pytest.mark.parametrize("path, cell, _refs", TABLE_CELLS, ids=[c[1][:30] for c in TABLE_CELLS])
def test_the_table_cell_says(path, cell, _refs):
    assert cell in " ".join(path.read_text(encoding="utf-8").split())


def test_the_machine_checkable_list_of_the_gate_names_landed_and_says_when_the_dod_checks_it():
    text = " ".join(COMMANDS.read_text(encoding="utf-8").split())
    assert (
        "`unchanged`, `read-only`, `landed`) run once, except the implicit `landed` of a definition of done: "
        "it is checked before the `command` criteria and again after them." in text
    )


def test_nothing_but_the_pinned_sentences_remains():
    left = {}
    for name, (path, start, end, pins) in SECTIONS.items():
        text = _flat(path, start, end)
        for sentence, _refs in pins:
            text = text.replace(sentence, " ")
        left[name] = " ".join(re.sub(r"[#`>*-]+|\b\d\.", " ", text).split())
    assert left == {name: "" for name in SECTIONS}


def test_every_named_behaviour_test_exists():
    missing = []
    named = [refs for _n, _s, refs in _all_pins()] + [refs for _p, _c, refs in TABLE_CELLS]
    for refs in named:
        for part in (refs or "").split(" + "):
            if not part:
                continue
            file_name, _, test_name = part.partition("::")
            if not re.search(rf"^def {re.escape(test_name)}\(", (TESTS / file_name).read_text(encoding="utf-8"), re.M):
                missing.append(part)
    assert missing == []
