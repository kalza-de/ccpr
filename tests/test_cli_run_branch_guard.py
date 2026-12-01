"""A writing `ccpr` command refuses to run while the main checkout has a `run/*` branch
checked out: a run builds in its own worktree, and the engine commits its state on whatever
branch the main checkout has. The same goes for a `sprint/*` branch (a sprint builds in its own worktree), also
for an open run that recorded a sprint without a worktree. Ordinary branches and linked worktrees stay supported.
"""

import json

from ccpr.engine import runs
from _cli_engine_test_helpers import make_project, run_ccpr, git
from _run_worktree_test_helpers import branches as _branches, project as _project, start as _start, worktree_of as _wt


def _project_with_item(tmp_path):
    root = make_project(tmp_path)
    added = run_ccpr(root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium", "--json")
    assert added.returncode == 0, added.stderr
    return root, json.loads(added.stdout)["fields"]["id"]


def test_a_writing_command_refuses_on_a_run_branch_naming_it_and_the_way_out_and_commits_nothing(tmp_path):
    root, item = _project_with_item(tmp_path)
    git(root, "checkout", "-q", "-b", "run/change-ab12")
    head = git(root, "rev-parse", "HEAD")

    result = run_ccpr(root, "item", "set", item, "--title", "changed")

    assert result.returncode == 1
    assert str(root.resolve()) in result.stderr
    assert "main checkout" in result.stderr and "run/change-ab12" in result.stderr
    assert "switch it back to the integration branch first" in result.stderr
    assert git(root, "rev-parse", "HEAD") == head
    assert "changed" not in run_ccpr(root, "item", "show", item).stdout


def test_runs_start_refuses_on_a_run_branch_and_creates_no_worktree(tmp_path):
    root = _project(tmp_path)
    git(root, "checkout", "-q", "-b", "run/change-ab12")
    branches = _branches(root)

    result = run_ccpr(root, "runs", "start", "in-worktree")

    assert result.returncode == 1
    assert "run/change-ab12" in result.stderr
    assert _branches(root) == branches
    assert not (root.parent / "project.worktrees").exists()


def test_the_way_out_of_the_run_branch_refusal_works(tmp_path):
    root, item = _project_with_item(tmp_path)
    integration = git(root, "branch", "--show-current").strip()
    git(root, "checkout", "-q", "-b", "run/change-ab12")
    assert run_ccpr(root, "item", "set", item, "--title", "x").returncode == 1

    git(root, "checkout", "-q", integration)  # "switch it back to the integration branch"

    assert run_ccpr(root, "item", "set", item, "--title", "x").returncode == 0


def test_read_only_commands_still_work_on_a_run_branch(tmp_path):
    root, item = _project_with_item(tmp_path)
    git(root, "checkout", "-q", "-b", "run/change-ab12")

    assert run_ccpr(root, "item", "show", item).returncode == 0
    assert run_ccpr(root, "runs").returncode == 0
    assert run_ccpr(root, "item", "list").returncode == 0


def test_a_writing_command_refuses_on_a_sprint_branch_naming_it_and_the_way_out_and_commits_nothing(tmp_path):
    root, item = _project_with_item(tmp_path)
    git(root, "checkout", "-q", "-b", "sprint/one")
    head = git(root, "rev-parse", "HEAD")

    result = run_ccpr(root, "item", "set", item, "--title", "changed")

    assert result.returncode == 1
    assert str(root.resolve()) in result.stderr
    assert "main checkout" in result.stderr and "sprint/one" in result.stderr
    assert "a sprint builds in its own worktree" in result.stderr
    assert "switch it back to the integration branch first" in result.stderr
    assert git(root, "rev-parse", "HEAD") == head
    assert "changed" not in run_ccpr(root, "item", "show", item).stdout


def test_a_writing_command_is_refused_on_a_sprint_branch_although_an_open_run_recorded_a_sprint_without_a_worktree(
    tmp_path,
):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    base = git(root, "branch", "--show-current").strip()
    runs.update(root, run_id, "sprint", sprint="One", sprint_base=base)
    git(root, "checkout", "-q", "-b", "sprint/One")
    head = git(root, "rev-parse", "HEAD")

    result = run_ccpr(root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium")

    assert result.returncode == 1
    assert "sprint/One" in result.stderr and "a sprint builds in its own worktree" in result.stderr
    assert git(root, "rev-parse", "HEAD") == head


def test_the_way_out_of_the_sprint_branch_refusal_works(tmp_path):
    root, item = _project_with_item(tmp_path)
    integration = git(root, "branch", "--show-current").strip()
    git(root, "checkout", "-q", "-b", "sprint/one")
    assert run_ccpr(root, "item", "set", item, "--title", "x").returncode == 1

    git(root, "checkout", "-q", integration)  # "switch it back to the integration branch first"

    assert run_ccpr(root, "item", "set", item, "--title", "x").returncode == 0


def test_read_only_commands_still_work_on_a_sprint_branch(tmp_path):
    root, item = _project_with_item(tmp_path)
    git(root, "checkout", "-q", "-b", "sprint/one")

    assert run_ccpr(root, "item", "show", item).returncode == 0
    assert run_ccpr(root, "runs").returncode == 0
    assert run_ccpr(root, "item", "list").returncode == 0


def test_runs_start_refuses_on_a_sprint_branch_and_creates_nothing(tmp_path):
    root = _project(tmp_path)
    git(root, "checkout", "-q", "-b", "sprint/one")
    branches = _branches(root)

    result = run_ccpr(root, "runs", "start", "in-worktree")

    assert result.returncode == 1 and "sprint/one" in result.stderr
    assert _branches(root) == branches
    assert not (root.parent / "project.worktrees").exists()


def test_a_branch_that_only_starts_like_run_is_not_refused(tmp_path):
    root, item = _project_with_item(tmp_path)
    git(root, "checkout", "-q", "-b", "running/fast")

    assert run_ccpr(root, "item", "set", item, "--title", "ok").returncode == 0


def test_a_linked_worktree_on_a_run_branch_does_not_stop_commands_in_the_main_checkout(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    assert git(_wt(root, run_id), "branch", "--show-current").strip() == f"run/{run_id}"

    assert run_ccpr(root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium").returncode == 0
