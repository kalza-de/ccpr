"""`ccpr.engine.landing` for a run whose sprint lives in its worktree: the branch is `sprint/<name>` and the path
the sprint worktree, one test per path next to the run worktree's (`test_engine_landing.py`) and the run without
a worktree. Paths the phase commits on the base branch itself do not count as the base having moved.
"""

import pytest

from ccpr.engine import gitops, landing, runs, worktrees

from _cli_engine_test_helpers import git
from _run_worktree_test_helpers import start as start_run_in_worktree
from _sprint_worktree_test_helpers import SPRINT_BRANCH, commit_file, started_sprint


def _sprint(tmp_path):
    root, run_id, wt = started_sprint(tmp_path)
    return root, run_id, wt, runs.load_run(root, run_id)


def test_land_merges_the_base_branch_into_the_sprint_branch_in_the_sprint_worktree(tmp_path):
    root, _run_id, wt, run_state = _sprint(tmp_path)
    moved = commit_file(root, "code.txt", "main moved\n")

    result = landing.land(root, run_state)

    assert result.merged is True
    assert (result.worktree, result.branch, result.integration_branch) == (str(wt), SPRINT_BRANCH, "main")
    assert git(wt, "log", "-1", "--format=%s").strip() == f"Merge branch 'main' into {SPRINT_BRANCH}"
    assert gitops.is_ancestor(root, moved, SPRINT_BRANCH)
    assert gitops.current_branch(root) == "main" and gitops.current_branch(wt) == SPRINT_BRANCH


def test_land_merges_nothing_when_the_base_branch_only_moved_in_engine_state(tmp_path):
    root, _run_id, wt, run_state = _sprint(tmp_path)
    head = git(wt, "rev-parse", "HEAD")

    result = landing.land(root, run_state)

    assert result.merged is False and result.branch == SPRINT_BRANCH
    assert git(wt, "rev-parse", "HEAD") == head


def test_land_of_a_run_without_any_worktree_changes_nothing(tmp_path):
    root, run_id, _wt, _state = _sprint(tmp_path)
    without = runs.load_run(root, run_id)
    without = type(without)(**{**without.__dict__, "sprint_worktree": False, "sprint": None})

    result = landing.land(root, without)

    assert (result.worktree, result.branch, result.merged) == (None, None, False)


def test_land_of_a_run_in_a_worktree_still_uses_its_run_branch(tmp_path):
    from _run_worktree_test_helpers import project, worktree_of

    root = project(tmp_path, setup=None)
    run_id = start_run_in_worktree(root)["run"]
    commit_file(root, "code.txt", "moved\n")

    result = landing.land(root, runs.load_run(root, run_id))

    assert (result.branch, result.worktree) == (f"run/{run_id}", str(worktree_of(root, run_id)))


def test_land_names_the_sprint_branch_when_the_worktree_has_another_branch_checked_out(tmp_path):
    root, _run_id, wt, run_state = _sprint(tmp_path)
    git(wt, "switch", "-q", "-c", "elsewhere")

    with pytest.raises(landing.LandingError) as refusal:
        landing.land(root, run_state)

    message = str(refusal.value)
    assert f"not {SPRINT_BRANCH}" in message and f"switch {SPRINT_BRANCH}" in message


def test_land_names_the_sprint_branch_when_the_worktree_directory_is_missing(tmp_path):
    root, _run_id, wt, run_state = _sprint(tmp_path)
    git(wt, "switch", "-q", "--detach")
    import shutil

    shutil.rmtree(wt)

    with pytest.raises(landing.LandingError) as refusal:
        landing.land(root, run_state)

    assert f"worktree add {wt} {SPRINT_BRANCH}" in str(refusal.value)


def test_a_conflict_with_the_base_branch_names_the_sprint_branch_and_leaves_the_merge_open_in_its_worktree(tmp_path):
    root, _run_id, wt, run_state = _sprint(tmp_path)
    commit_file(wt, "shared.txt", "sprint side\n")
    commit_file(root, "shared.txt", "main side\n")

    with pytest.raises(landing.LandingConflictError) as refusal:
        landing.land(root, run_state)

    assert f"merging main into {SPRINT_BRANCH} conflicts in shared.txt" in str(refusal.value)
    assert (wt / "shared.txt").read_text().startswith("<<<<<<<")
    assert gitops.current_branch(root) == "main"


def test_land_refuses_a_protected_path_changed_on_the_sprint_branch_naming_the_branch(tmp_path):
    root, _run_id, wt, run_state = _sprint(tmp_path)
    commit_file(wt, "ccpr.config.yml", "changed\n")

    with pytest.raises(landing.LandingError) as refusal:
        landing.land(root, run_state)

    assert f"the branch {SPRINT_BRANCH} changes protected paths" in str(refusal.value)


def test_not_landed_says_so_with_the_way_out_naming_ccpr_runs_land_and_a_new_holistic_review(tmp_path):
    root, _run_id, _wt, run_state = _sprint(tmp_path)
    commit_file(root, "code.txt", "main moved\n")

    reason = landing.not_landed_reason(root, run_state)

    assert reason == (
        f"the integration branch main has changes the run branch {SPRINT_BRANCH} lacks -- run `ccpr runs land`, "
        "then the holistic review again (`holistic-review/review`), then the gate again"
    )


def test_a_run_branch_keeps_the_way_out_of_the_gate_only(tmp_path):
    from _run_worktree_test_helpers import project

    root = project(tmp_path, setup=None)
    run_id = start_run_in_worktree(root)["run"]
    commit_file(root, "code.txt", "moved\n")

    reason = landing.not_landed_reason(root, runs.load_run(root, run_id))

    assert reason.endswith("run `ccpr runs land`, then the gate again")


def test_paths_given_to_ignore_do_not_count_as_the_base_branch_having_moved(tmp_path):
    root, _run_id, _wt, run_state = _sprint(tmp_path)
    commit_file(root, ".ccpr-docs/project/sprint.md", "the sprint document\n")
    commit_file(root, ".claude/rules/new.md", "a rule\n")

    assert landing.not_landed_reason(root, run_state) is not None
    assert landing.not_landed_reason(root, run_state, ignore_paths=(".ccpr-docs/project/sprint.md",)) is not None
    assert (
        landing.not_landed_reason(root, run_state, ignore_paths=(".ccpr-docs/project/sprint.md", ".claude/rules/**"))
        is None
    )


def test_a_code_change_next_to_ignored_paths_still_counts(tmp_path):
    root, _run_id, _wt, run_state = _sprint(tmp_path)
    commit_file(root, ".ccpr-docs/project/sprint.md", "the sprint document\n")
    commit_file(root, "src/code.py", "x = 1\n")

    assert landing.not_landed_reason(root, run_state, ignore_paths=(".ccpr-docs/project/sprint.md",)) is not None


def test_not_landed_refuses_an_uncommitted_change_in_the_sprint_worktree(tmp_path):
    root, _run_id, wt, run_state = _sprint(tmp_path)
    (wt / "dirty.txt").write_text("x\n")

    assert "the worktree" in landing.not_landed_reason(root, run_state)
    assert "uncommitted changes: dirty.txt" in landing.not_landed_reason(root, run_state)


def test_not_landed_passes_for_a_run_without_a_worktree(tmp_path):
    root, run_id, _wt, _state = _sprint(tmp_path)
    plain = type(_state)(**{**_state.__dict__, "sprint_worktree": False})

    assert landing.not_landed_reason(root, plain) is None


def test_the_sprint_range_after_a_landing_excludes_what_the_base_branch_brought(tmp_path):
    """Case 3: the base moved in code after the sprint started and the landing merged it in."""
    root, _run_id, wt, run_state = _sprint(tmp_path)
    own = commit_file(wt, "sprint.txt", "built in the sprint\n")
    moved = commit_file(root, "code.txt", "main moved\n")
    landing.land(root, run_state)

    review_range = worktrees.review_range(root, run_state)

    listed = git(root, "log", "--format=%H", f"{review_range.base}..{review_range.head}").split()
    assert own in listed and moved not in listed
    assert gitops.is_ancestor(root, moved, review_range.head)
    changed = git(root, "diff", "--name-only", f"{review_range.base}...{review_range.head}").split()
    assert changed == ["sprint.txt"]


def test_merging_the_sprint_branch_into_the_base_branch_makes_a_merge_commit_without_switching_the_checkout(tmp_path):
    root, run_id, wt, run_state = _sprint(tmp_path)
    commit_file(wt, "sprint.txt", "built\n")

    integration, merge_commit = landing.merge_run_branch(root, run_state)

    assert (integration, merge_commit) == ("main", git(root, "rev-parse", "HEAD").strip())
    assert gitops.current_branch(root) == "main"
    message = git(root, "log", "-1", "--format=%B").strip()
    assert message.splitlines()[0] == f"Merge branch '{SPRINT_BRANCH}' into main"
    assert f"run: {run_id}" in message.splitlines() and "sprint: APP Sprint 1" in message.splitlines()
    assert len(git(root, "log", "-1", "--format=%P").split()) == 2
    assert (root / "sprint.txt").exists()


def test_a_sprint_branch_that_the_base_branch_already_has_is_nothing_to_merge(tmp_path):
    root, _run_id, _wt, run_state = _sprint(tmp_path)
    head = git(root, "rev-parse", "HEAD")

    assert landing.merge_run_branch(root, run_state) == ("main", None)
    assert git(root, "rev-parse", "HEAD") == head


def test_a_sprint_merge_that_conflicts_is_aborted_and_names_the_way_out_of_a_decision(tmp_path):
    root, run_id, wt, run_state = _sprint(tmp_path)
    commit_file(wt, "shared.txt", "sprint side\n")
    commit_file(root, "shared.txt", "main side\n")

    with pytest.raises(landing.RunMergeError) as refusal:
        landing.merge_run_branch(root, run_state)

    assert str(refusal.value) == (
        f"run {run_id} stays open: merging {SPRINT_BRANCH} into main failed: conflicts in shared.txt; nothing was "
        "merged -- run `ccpr runs land` (it merges the integration branch into the run branch), then decide again"
    )
    assert git(root, "status", "--porcelain", "--untracked-files=no").strip() == ""
    assert not (root / ".git" / "MERGE_HEAD").exists()


def test_a_sprint_merge_that_fails_without_a_conflict_says_to_fix_the_cause_then_decide_again(tmp_path, monkeypatch):
    root, run_id, wt, run_state = _sprint(tmp_path)
    commit_file(wt, "sprint.txt", "built\n")
    run_file_before = runs.load_run(root, run_id)

    def failing_merge(*_args, **_kwargs):
        raise gitops.GitError("merge exploded")

    monkeypatch.setattr(gitops, "merge_no_ff", failing_merge)

    with pytest.raises(landing.RunMergeError) as refusal:
        landing.merge_run_branch(root, run_state)

    message = str(refusal.value)
    assert message == (
        f"run {run_id} stays open: merging {SPRINT_BRANCH} into main failed: merge exploded; nothing was merged "
        "-- fix the cause, then decide again"
    )
    assert "run decide again" not in message and "ccpr gate" not in message
    assert runs.load_run(root, run_id) == run_file_before


def test_closing_the_worktree_after_the_merge_removes_it_and_deletes_the_merged_sprint_branch(tmp_path):
    root, _run_id, wt, run_state = _sprint(tmp_path)
    commit_file(wt, "sprint.txt", "built\n")
    integration, merge_commit = landing.merge_run_branch(root, run_state)

    closure = landing.close_worktree(root, run_state, integration, merge_commit)

    assert (closure.branch, closure.worktree, closure.worktree_removed, closure.branch_deleted) == (
        SPRINT_BRANCH,
        str(wt),
        True,
        True,
    )
    assert not wt.exists() and not gitops.branch_exists(root, SPRINT_BRANCH)


def test_abandoning_the_worktree_removes_it_and_keeps_the_sprint_branch(tmp_path):
    root, _run_id, wt, run_state = _sprint(tmp_path)

    closure = landing.abandon_worktree(root, run_state)

    assert (closure["branch"], closure["worktree_removed"], closure["branch_kept"]) == (SPRINT_BRANCH, True, True)
    assert closure["delete_branch"].endswith(f"branch -D {SPRINT_BRANCH}")
    assert not wt.exists() and gitops.branch_exists(root, SPRINT_BRANCH)


def test_a_mirror_failure_after_the_close_still_removes_the_sprint_worktree(tmp_path):
    root, _run_id, wt, run_state = _sprint(tmp_path)

    failure = landing.mirror_failure_after_cleanup(root, run_state, runs.WorkItemMirrorError("tracker down"))

    assert "tracker down" in str(failure) and f"removed worktree {wt}" in str(failure)
    assert f"kept branch {SPRINT_BRANCH}" in str(failure)
    assert not wt.exists()


def test_a_mirror_failure_of_a_run_without_a_worktree_is_returned_unchanged(tmp_path):
    root, _run_id, wt, run_state = _sprint(tmp_path)
    plain = type(run_state)(**{**run_state.__dict__, "sprint_worktree": False})
    failure = runs.WorkItemMirrorError("tracker down")

    assert landing.mirror_failure_after_cleanup(root, plain, failure) is failure
    assert wt.exists()


def test_brought_in_integration_names_the_base_branch_once_the_sprint_branch_has_its_changes(tmp_path):
    root, _run_id, _wt, run_state = _sprint(tmp_path)
    commit_file(root, "code.txt", "main moved\n")

    assert landing.brought_in_integration(root, run_state) is None
    landing.land(root, run_state)
    assert landing.brought_in_integration(root, run_state) == "refs/heads/main"


def test_brought_in_integration_of_a_run_without_a_worktree_is_none(tmp_path):
    root, _run_id, _wt, run_state = _sprint(tmp_path)
    plain = type(run_state)(**{**run_state.__dict__, "sprint_worktree": False})

    assert landing.brought_in_integration(root, plain) is None
