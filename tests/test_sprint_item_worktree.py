"""`ccpr sprint worktree <id>` of a sprint in its worktree: the item branch starts from and is rebased onto the run's
`sprint/<name>`, not onto the branch the main checkout has. The command takes the standard `--run`.
"""

import json

from ccpr.engine import gitops

from _cli_engine_test_helpers import git, make_project, run_ccpr
from _sprint_worktree_test_helpers import SPRINT_BRANCH, commit_file, started_sprint, sprint_config


def _item_worktree(root, item="IC-1"):
    return root.parent / "project.worktrees" / item


def _prepare(root, item="IC-1", *extra):
    result = run_ccpr(root, "sprint", "worktree", item, "--json", *extra)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_the_item_branch_starts_from_the_sprint_branch_not_from_the_base_branch(tmp_path):
    root, _run_id, sprint_wt = started_sprint(tmp_path)
    built = commit_file(sprint_wt, "merged-item.txt", "an earlier item\n")

    payload = _prepare(root)

    assert payload["integration_branch"] == SPRINT_BRANCH
    assert payload["created"] is True and payload["commits"] == []
    assert gitops.is_ancestor(root, built, "item/IC-1")
    assert (_item_worktree(root) / "merged-item.txt").exists()
    assert not (root / "merged-item.txt").exists()
    assert gitops.current_branch(root) == "main"


def test_an_existing_item_branch_is_rebased_onto_the_sprint_branch_and_its_commits_are_listed(tmp_path):
    root, _run_id, sprint_wt = started_sprint(tmp_path)
    _prepare(root)
    own = commit_file(_item_worktree(root), "item.txt", "item work\n", "feat: item work")
    commit_file(sprint_wt, "other-item.txt", "another item merged\n")

    payload = _prepare(root)

    assert payload["created"] is False and payload["rebased"] is True
    assert [c["subject"] for c in payload["commits"]] == ["feat: item work"]
    assert payload["commits"][0]["hash"] != own
    assert (_item_worktree(root) / "other-item.txt").exists()


def test_the_item_worktree_ignores_what_only_the_base_branch_has(tmp_path):
    root, _run_id, _sprint_wt = started_sprint(tmp_path)
    commit_file(root, "base-only.txt", "moved on the base branch\n")

    _prepare(root)

    assert not (_item_worktree(root) / "base-only.txt").exists()


def test_the_run_flag_names_the_run_whose_sprint_branch_is_used(tmp_path):
    root, run_id, sprint_wt = started_sprint(tmp_path)
    commit_file(sprint_wt, "merged-item.txt", "x\n")
    run_ccpr(root, "runs", "start", "bugfix")  # a second open run, so nothing is auto-selected

    payload = _prepare(root, "IC-1", "--run", run_id)

    assert payload["integration_branch"] == SPRINT_BRANCH


def test_two_open_runs_without_run_are_refused_like_every_other_command(tmp_path):
    root, _run_id, _sprint_wt = started_sprint(tmp_path)
    run_ccpr(root, "runs", "start", "bugfix")

    result = run_ccpr(root, "sprint", "worktree", "IC-1")

    assert result.returncode == 2
    assert "--run" in result.stderr or "several" in result.stderr
    assert not _item_worktree(root).exists()


def test_a_missing_sprint_branch_is_refused_naming_it_with_nothing_created(tmp_path):
    root, _run_id, sprint_wt = started_sprint(tmp_path)
    git(root, "worktree", "remove", "--force", str(sprint_wt))
    git(root, "branch", "-D", SPRINT_BRANCH)

    result = run_ccpr(root, "sprint", "worktree", "IC-1")

    assert result.returncode == 1
    assert f"the sprint branch {SPRINT_BRANCH} does not exist" in result.stderr
    assert not _item_worktree(root).exists()


def test_a_run_without_a_sprint_worktree_keeps_the_branch_of_the_main_checkout(tmp_path):
    root = make_project(tmp_path, config=sprint_config())
    run_ccpr(root, "runs", "start", "sprint-loop")

    payload = _prepare(root)

    assert payload["integration_branch"] == "main"


def test_a_project_without_an_open_run_keeps_the_branch_of_the_main_checkout(tmp_path):
    root = make_project(tmp_path, config=sprint_config())

    payload = _prepare(root)

    assert payload["integration_branch"] == "main"


def test_a_run_whose_sprint_branch_is_checked_out_in_the_main_checkout_still_uses_that_branch(tmp_path):
    from _engine_test_helpers import FILES_WORK_ITEMS_CONFIG
    from _legacy_sprint import start_legacy_sprint

    root = make_project(tmp_path, config=sprint_config())
    run_id = json.loads(run_ccpr(root, "runs", "start", "sprint-loop", "--json").stdout)["run"]
    start_legacy_sprint(None, root, run_id, work_items_config=FILES_WORK_ITEMS_CONFIG, project_key="APP")
    commit_file(root, "merged-item.txt", "an earlier item\n")

    payload = _prepare(root)

    assert payload["integration_branch"] == SPRINT_BRANCH
    assert (_item_worktree(root) / "merged-item.txt").exists()


def test_a_run_that_builds_in_a_worktree_of_its_own_does_not_make_its_run_branch_the_integration_branch(tmp_path):
    from _run_worktree_test_helpers import project, start

    root = project(tmp_path, setup=None)
    start(root)

    payload = _prepare(root)

    assert payload["integration_branch"] == "main"
