"""The handbook sentences about a recipe's `worktree: true`, the run's worktree, the `run/*` refusal and
init's `settings.local.json` entry, each pinned as written. The behaviour behind each is tested where the
comment under the sentence says.
"""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
COMMANDS = REPO_ROOT / "docs" / "handbook" / "commands.md"
ADR_0007 = REPO_ROOT / "docs" / "adr" / "0007-recipe-and-phase-model.md"


def _flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def _section(title, next_title):
    text = COMMANDS.read_text(encoding="utf-8")
    start = text.index(title)
    return " ".join(text[start : text.index(next_title, start)].split())


def test_runs_start_says_what_a_worktree_recipe_gets():
    # test_cli_runs_worktree.py::test_runs_start_builds_the_worktree_runs_the_setup_and_reports_its_path_as_json;
    # test_engine_run_worktrees.py (new branch from the integration branch, setup in the worktree, none without a command);
    # test_schema_recipe.py::test_worktree_defaults_to_false_and_accepts_a_boolean;
    # test_engine_runs_worktree.py::test_the_worktree_is_made_before_the_run_file_is_written
    assert (
        "A recipe with `worktree: true` (a boolean in its frontmatter, `false` when left out) gets its own git "
        "worktree: before it writes the run file, `ccpr runs start` creates `<project>.worktrees/<run id>` on a "
        "new branch `run/<run id>` from the branch checked out in the main checkout, and runs `commands.setup` of "
        "`ccpr.config.yml` in it if there is one."
    ) in _section("### `ccpr runs start`", "### `ccpr runs select`")


def test_runs_start_says_a_failing_setup_is_reported_with_status_and_output():
    # test_cli_runs_worktree.py::test_a_failing_setup_exits_one_naming_the_cause_and_leaves_nothing
    assert ("A failing setup is reported with its exit status and the last lines of its output.") in _section(
        "### `ccpr runs start`", "### `ccpr runs select`"
    )


def test_runs_start_says_what_is_refused_at_the_path_or_branch_and_the_way_out():
    # test_engine_run_worktrees.py::test_anything_at_the_path_is_refused_and_left_as_it_was (4 kinds);
    # ::test_an_existing_run_branch_is_refused_and_left_as_it_was;
    # test_cli_runs_worktree.py::test_a_refused_run_id_exits_one_leaves_what_was_there_and_starting_again_works
    assert (
        "Anything already at that path, or an existing `run/<run id>` branch, is refused with exit `1` and nothing "
        "is changed; the message says to start the run again, which picks another run id."
    ) in _section("### `ccpr runs start`", "### `ccpr runs select`")


def test_runs_start_says_what_a_failure_leaves_and_removes():
    # test_cli_runs_worktree.py::test_a_failing_setup_exits_one_naming_the_cause_and_leaves_nothing;
    # test_engine_runs_worktree.py (failing setup, commit failure, refusals, interrupt after the commit)
    assert (
        "If the worktree, its setup or the run file fails, `runs start` exits `1` naming the cause, writes no run "
        "file and no commit, and removes the worktree and branch it created itself, never one that was there before."
    ) in _section("### `ccpr runs start`", "### `ccpr runs select`")


def test_runs_start_says_the_run_file_records_the_worktree_and_an_old_file_runs_as_before():
    # test_engine_runs.py::test_a_run_file_leaves_worktree_out_while_it_is_false_and_writes_it_when_true;
    # ::test_a_run_file_without_worktree_loads_updates_and_stays_without_it;
    # test_cli_runs_worktree.py::test_a_recipe_without_the_field_starts_as_before_without_a_worktree_or_a_worktree_key
    assert (
        "The run file then has `worktree: true`, left out for any other run, and a run file without it runs as before."
    ) in _section("### `ccpr runs start`", "### `ccpr runs select`")


def test_runs_start_says_it_names_the_worktree_path():
    # test_cli_runs_worktree.py::test_runs_start_names_the_worktree_in_its_plain_output;
    # ::test_runs_start_builds_the_worktree_runs_the_setup_and_reports_its_path_as_json
    assert ("The command prints the line `worktree: <path>`, and `--json` has `worktree` with that path.") in _section(
        "### `ccpr runs start`", "### `ccpr runs select`"
    )


def test_runs_says_the_json_carries_the_worktree_path_only_for_such_a_run():
    # test_cli_runs_worktree.py::test_runs_lists_the_worktree_path_of_a_run_in_a_worktree_and_leaves_the_key_out_otherwise
    assert (
        "In `--json`, a run that builds in a worktree has `worktree` with its path; the field is left out for any "
        "other run."
    ) in _section("### `ccpr runs`", "### `ccpr runs start`")


def test_status_says_where_the_worktree_is_shown_and_that_it_is_left_out_otherwise():
    # test_cli_runs_worktree.py::test_status_names_the_worktree_of_a_run_in_a_worktree (line after `run base:` is
    # pinned by the order test below); ::test_status_of_a_run_without_the_record_has_no_worktree_field_or_line
    assert (
        "For a run that builds in a worktree (see [`ccpr runs start`](#ccpr-runs-start)), the text has the line "
        "`worktree: <path>` after `run base:` and `--json` has `worktree` with that path. Both are left out for "
        "any other run."
    ) in _section("### `ccpr status`", "### `ccpr next`")


def test_init_says_what_it_adds_to_settings_local_json():
    # test_cli_init_worktrees_directory.py (creates the file, absolute sibling path, keeps every other key and
    # entry, adds nothing twice, says what it added or that it was there, settings.json untouched by it, invalid
    # JSON stops it, a symlink stops it); test_install_settings_local_directories.py
    assert (
        "Adds the worktrees directory (`<project>.worktrees` next to the project, as an absolute path) to "
        "`permissions.additionalDirectories` in the user-local `.claude/settings.local.json`, never in "
        "`.claude/settings.json`, so that subagents may write in a run's worktree. It creates the file if it is "
        "missing, keeps every other key and entry, and adds nothing twice. It says what it added, or that the "
        "directory was already there."
    ) in _section("### `ccpr init`", "### `ccpr check`")
    # test_install_settings_local_directories.py::test_a_file_that_cannot_be_merged_is_refused_naming_it_and_left_as_it_was
    # (invalid JSON, not an object, `permissions` not an object, `additionalDirectories` not an array, unreadable),
    # ::test_a_symlinked_file_is_refused_and_its_target_left_alone and test_cli_init_worktrees_directory.py (exit 1)
    assert (
        "`init` stops with exit `1`, naming the file and writing nothing into it, if the file is a symlink, "
        "cannot be read, is not valid JSON, is not a JSON object, has a `permissions` that is not a JSON object, "
        "or has a `permissions.additionalDirectories` or a `permissions.allow` that is not a JSON array;"
    ) in _section("### `ccpr init`", "### `ccpr check`")


def test_the_guard_list_names_the_run_and_sprint_branches_and_the_old_layout_exception():
    # test_cli_run_branch_guard.py (refuses on a run or sprint branch naming it and the way out, commits nothing;
    # a branch only starting like run, and read-only commands are not refused) and test_cli_legacy_sprint.py
    text = _section("### Writes, commits and the git guard", "### Who may run what")

    assert (
        "the branch of a work item (`item/<id>`), of a run (`run/<run id>`) or of a sprint (`sprint/<name>`) is "
        "checked out in the project root." in text
    )
    assert (
        "The message names the branch and says to switch the main checkout back to the integration branch first. "
        "An open run that started its sprint before the sprint moved into its own worktree (its run file has a "
        "sprint and no `sprint_worktree`) finishes the old way with its sprint branch checked out in the main "
        "checkout, so that checkout is not refused while such a run is open."
    ) in text


def test_adr_0007_lists_the_worktree_flag_of_a_recipe():
    # test_schema_recipe.py::test_worktree_defaults_to_false_and_accepts_a_boolean
    assert (
        "and an optional boolean `worktree` (default `false`) that has `ccpr runs start` give the run its own git worktree."
    ) in _flat(ADR_0007)


def test_the_guard_list_says_a_run_in_a_worktree_leaves_the_main_checkout_on_its_branch():
    # test_cli_runs_worktree.py::test_runs_start_builds_the_worktree_runs_the_setup_and_reports_its_path_as_json
    # (the run is built on `run/<run id>` in the worktree); the guard itself is test_cli_run_branch_guard.py
    assert (
        "so run it in the main checkout; a run in a worktree builds in its own worktree and leaves the main "
        "checkout on its branch."
    ) in _section("### Writes, commits and the git guard", "### Who may run what")


def test_status_lists_the_worktree_of_the_run_in_its_snapshot():
    # test_cli_runs_worktree.py::test_status_names_the_worktree_of_a_run_in_a_worktree
    assert (
        "Snapshot of the run: id, recipe and version, phase and iteration, base commits, the run's worktree "
        "(see below), effective team, status, next action,"
    ) in _section("### `ccpr status`", "### `ccpr next`")


def test_init_numbers_the_self_test_as_step_eight_after_the_settings_local_step():
    # test_cli_init_worktrees_directory.py (the settings.local.json step runs before the self-test)
    assert "8. Runs a self-test (agent copies, settings and hooks;" in _section("### `ccpr init`", "### `ccpr check`")


def test_runs_start_says_the_run_branch_starts_from_the_last_commit_without_uncommitted_changes_or_the_run_file():
    # test_engine_run_worktrees.py::test_uncommitted_changes_of_the_main_checkout_are_not_on_the_run_branch;
    # test_engine_runs_worktree.py::test_the_run_file_is_not_on_the_run_branch_which_stays_at_the_commit_before_the_start_commit
    assert (
        "The run branch starts from the last commit of that branch (`refs/heads/<branch>`), so uncommitted "
        "changes in the main checkout, and the run file itself, which is committed afterwards, are not on "
        "`run/<run id>`."
    ) in _section("### `ccpr runs start`", "### `ccpr runs select`")
