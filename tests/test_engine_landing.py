"""Engine-level checks of `ccpr.engine.landing` that a real git fixture cannot reach through the CLI."""

from pathlib import Path

import pytest

from ccpr.engine import gitops, landing, runs

from _cli_engine_test_helpers import git
from _run_worktree_test_helpers import commit_file, project, start, worktree_of


def _started(tmp_path):
    root = project(tmp_path, setup=None)
    run_id = start(root)["run"]
    return root, run_id, runs.load_run(root, run_id)


def test_a_protected_change_that_only_shows_after_the_merge_is_refused_and_the_merge_stays(tmp_path, monkeypatch):
    root, run_id, run_state = _started(tmp_path)
    commit_file(root, "other.txt", "other\n")
    real = landing._protected_changes
    calls = []

    def second_look_finds_one(project_root, run_range):
        calls.append(1)
        return real(project_root, run_range) if len(calls) == 1 else [("a" * 40, "ccpr.config.yml", True)]

    monkeypatch.setattr(landing, "_protected_changes", second_look_finds_one)

    with pytest.raises(landing.LandingError, match="aaaaaaa ccpr.config.yml"):
        landing.land(root, run_state)

    assert len(calls) == 2
    assert (
        git(worktree_of(root, run_id), "log", "-1", "--format=%s").strip() == f"Merge branch 'main' into run/{run_id}"
    )


def _conflicting_run(tmp_path):
    root, run_id, run_state = _started(tmp_path)
    commit_file(worktree_of(root, run_id), "shared.txt", "run side\n")
    commit_file(root, "shared.txt", "main side\n")  # moved after the landing, the race `landed` cannot see
    return root, run_id, run_state


def test_merging_the_run_branch_into_a_moved_integration_branch_that_conflicts_is_aborted_and_names_ccpr_runs_land(
    tmp_path,
):
    root, run_id, run_state = _conflicting_run(tmp_path)
    head = git(root, "rev-parse", "HEAD").strip()

    with pytest.raises(landing.RunMergeError) as raised:
        landing.merge_run_branch(root, run_state)

    assert str(raised.value) == (
        f"run {run_id} stays open: merging run/{run_id} into main failed: conflicts in shared.txt; nothing was merged "
        "-- run `ccpr runs land` (it merges the integration branch into the run branch), then `ccpr gate` again"
    )
    assert git(root, "rev-parse", "HEAD").strip() == head
    assert git(root, "status", "--porcelain").strip() == ""
    assert not (root / ".git" / "MERGE_HEAD").exists()


def test_a_merge_that_cannot_be_aborted_says_a_human_must_finish_or_abort_it(tmp_path, monkeypatch):
    root, _run_id, run_state = _conflicting_run(tmp_path)
    real = gitops.run_git

    def abort_does_nothing(argv, **kwargs):
        if argv[-2:] == ["merge", "--abort"]:
            return real(["git", "--version"], **kwargs)
        return real(argv, **kwargs)

    monkeypatch.setattr(gitops, "run_git", abort_does_nothing)

    with pytest.raises(landing.RunMergeError, match="the merge could not be aborted, a human must finish or abort it"):
        landing.merge_run_branch(root, run_state)

    assert (root / ".git" / "MERGE_HEAD").exists()
    real(["git", "-C", str(root), "merge", "--abort"], check=True)


def test_a_run_branch_that_is_already_in_the_integration_branch_has_nothing_to_merge(tmp_path):
    root, run_id, run_state = _started(tmp_path)
    head = git(root, "rev-parse", "HEAD").strip()

    assert landing.merge_run_branch(root, run_state) == ("main", None)
    assert git(root, "rev-parse", "HEAD").strip() == head


def test_the_integration_branch_is_brought_in_when_it_moved_only_in_the_engine_state(tmp_path):
    root, _run_id, run_state = _started(tmp_path)

    assert landing.brought_in_integration(root, run_state) == "refs/heads/main"


def test_the_integration_branch_is_not_brought_in_while_it_has_a_code_change_the_run_branch_lacks(tmp_path):
    root, _run_id, run_state = _started(tmp_path)
    commit_file(root, "other.txt", "other\n")

    assert landing.brought_in_integration(root, run_state) is None


def test_the_integration_branch_is_brought_in_after_the_landing_merge(tmp_path):
    root, _run_id, run_state = _started(tmp_path)
    commit_file(root, "other.txt", "other\n")
    landing.land(root, run_state)

    assert landing.brought_in_integration(root, run_state) == "refs/heads/main"


def test_nothing_is_brought_in_when_the_range_cannot_be_determined(tmp_path):
    root, _run_id, run_state = _started(tmp_path)
    git(root, "checkout", "-q", "--detach")

    assert landing.brought_in_integration(root, run_state) is None


def test_nothing_is_brought_in_for_a_run_without_a_worktree(tmp_path):
    root, _run_id, run_state = _started(tmp_path)
    plain = runs.load_run(root, start(root, "plain")["run"])

    assert landing.brought_in_integration(root, plain) is None


def test_the_closure_lines_are_free_of_terminal_escapes(tmp_path):
    closure = {
        "branch": "run/x\x1b[31m",
        "worktree": "/w\x1b[32m",
        "integration_branch": "main\x1b[33m",
        "merge_commit": None,
        "worktree_removed": True,
        "branch_deleted": True,
        "left": [{"what": "branch\x1b[34m", "how": "do\x1b[35m"}],
    }

    lines = landing.closure_lines(closure)

    assert len(lines) == 4
    assert not any("\x1b" in line for line in lines)


def test_a_protected_path_with_a_terminal_escape_is_listed_without_it(tmp_path):
    _root, _run_id, run_state = _started(tmp_path)

    reason = landing._protected_reason(tmp_path, run_state, [("a" * 40, ".claude/x\x1b[31m", False)])

    assert ".claude/x" in reason
    assert "\x1b" not in reason


def _unmerged_branch_without_worktree(tmp_path):
    root, run_id, run_state = _started(tmp_path)
    commit_file(worktree_of(root, run_id), "own.txt", "own\n")
    git(root, "worktree", "remove", "--force", str(worktree_of(root, run_id)))
    return root, run_id, run_state


def test_a_branch_with_commits_that_are_not_merged_is_left_and_named_not_deleted(tmp_path):
    root, run_id, run_state = _unmerged_branch_without_worktree(tmp_path)

    left = landing.delete_branch(root, run_state, "abc1234")

    assert [item["what"] for item in left] == [f"branch run/{run_id}"]
    assert f"run/{run_id}" in git(root, "branch", "--list", f"run/{run_id}")


def test_a_branch_left_after_a_close_without_a_merge_commit_does_not_name_a_merge(tmp_path):
    root, _run_id, run_state = _unmerged_branch_without_worktree(tmp_path)

    left = landing.delete_branch(root, run_state, None)

    assert "its merge" not in left[0]["how"]


def test_the_delete_branch_command_quotes_a_project_path_with_a_space():
    command = landing.delete_branch_command(Path("/a b/project"), "run/x")

    assert command == "git -C '/a b/project' branch -D run/x"


def test_the_way_out_of_a_merge_that_cannot_be_aborted_works_from_the_message_text(tmp_path, monkeypatch):
    from _run_worktree_test_helpers import run_named

    root, _run_id, run_state = _conflicting_run(tmp_path)
    real = gitops.run_git
    with monkeypatch.context() as patched:
        patched.setattr(
            gitops,
            "run_git",
            lambda argv, **kwargs: real(["git", "--version"] if argv[-2:] == ["merge", "--abort"] else argv, **kwargs),
        )
        with pytest.raises(landing.RunMergeError) as raised:
            landing.merge_run_branch(root, run_state)
    monkeypatch.chdir(root)

    assert run_named(str(raised.value), "git merge --abort").returncode == 0

    assert not (root / ".git" / "MERGE_HEAD").exists()
