"""A run whose sprint branch is checked out in the main checkout (it started its sprint before the sprint moved
into its own worktree) finishes the old way: the refusal of writing commands on a `sprint/*` checkout does not
block it, and `decide` merges the sprint branch into its base branch from there.
"""

import json

from _cli_engine_test_helpers import commit_all, git, make_project, run_ccpr
from _engine_test_helpers import FILES_WORK_ITEMS_CONFIG
from _legacy_sprint import start_legacy_sprint
from _sprint_worktree_test_helpers import SPRINT_BRANCH, sprint_config


def _legacy_run(tmp_path):
    """`(project root, run id)` of a `sprint-loop` run whose sprint branch is checked out in the main checkout."""
    root = make_project(tmp_path, config=sprint_config())
    (root / ".gitignore").write_text(".ccpr-state/workitems.lock\n")  # what `ccpr init` does
    commit_all(root, "ignore the work item lock")
    started = run_ccpr(root, "runs", "start", "sprint-loop", "--json")
    assert started.returncode == 0, started.stderr
    run_id = json.loads(started.stdout)["run"]
    start_legacy_sprint(None, root, run_id, work_items_config=FILES_WORK_ITEMS_CONFIG, project_key="APP")
    assert git(root, "branch", "--show-current").strip() == SPRINT_BRANCH
    return root, run_id


def _item(root):
    added = run_ccpr(root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium", "--json")
    assert added.returncode == 0, added.stderr
    return json.loads(added.stdout)["fields"]["id"]


def test_a_writing_command_is_not_refused_while_a_legacy_run_has_its_sprint_branch_checked_out(tmp_path):
    root, _run_id = _legacy_run(tmp_path)

    result = run_ccpr(root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium")

    assert result.returncode == 0, result.stderr


def test_a_sprint_branch_that_is_no_open_runs_sprint_is_refused_although_a_legacy_run_is_open(tmp_path):
    root, _run_id = _legacy_run(tmp_path)
    git(root, "checkout", "-q", "-b", "sprint/APP-Sprint-9")

    result = run_ccpr(root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium")

    assert result.returncode == 1 and "sprint/APP-Sprint-9" in result.stderr


def test_a_closed_legacy_run_does_not_lift_the_refusal(tmp_path):
    root, run_id = _legacy_run(tmp_path)
    assert run_ccpr(root, "runs", "abandon", run_id, "--reason", "done with it").returncode == 0
    git(root, "checkout", "-q", SPRINT_BRANCH)

    result = run_ccpr(root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium")

    assert result.returncode == 1 and SPRINT_BRANCH in result.stderr


def test_a_run_that_recorded_its_sprint_in_a_worktree_does_not_lift_the_refusal(tmp_path):
    root = make_project(tmp_path, config=sprint_config())
    run_id = json.loads(run_ccpr(root, "runs", "start", "sprint-loop", "--json").stdout)["run"]
    assert run_ccpr(root, "sprint", "start").returncode == 0
    git(root, "worktree", "remove", "--force", str(root.parent / "project.worktrees" / run_id))
    git(root, "checkout", "-q", SPRINT_BRANCH)  # the run's own sprint branch, checked out in the main checkout

    result = run_ccpr(root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium")

    assert result.returncode == 1 and SPRINT_BRANCH in result.stderr


def test_an_open_run_without_a_sprint_does_not_lift_the_refusal(tmp_path):
    root = make_project(tmp_path, config=sprint_config())
    run_ccpr(root, "runs", "start", "sprint-loop")
    git(root, "checkout", "-q", "-b", SPRINT_BRANCH)

    result = run_ccpr(root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium")

    assert result.returncode == 1 and SPRINT_BRANCH in result.stderr


def test_the_legacy_run_proceeds_through_the_gate_and_decide_and_closes_on_the_base_branch(tmp_path):
    root, run_id = _legacy_run(tmp_path)
    (root / "built-in-the-sprint.md").write_text("built\n")
    git(root, "add", "--", "built-in-the-sprint.md")
    git(root, "commit", "-q", "-m", "build in the sprint")
    assert run_ccpr(root, "step", "done", "implement").returncode == 0
    passed = run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass", "--non-interactive", "--json")
    assert passed.returncode == 0, passed.stdout + passed.stderr
    decision = json.loads(run_ccpr(root, "status", "--json").stdout)["decisions_open"][0]

    decided = run_ccpr(root, "decide", decision, "next-iteration")

    assert decided.returncode == 0, decided.stderr
    assert git(root, "branch", "--show-current").strip() == "main"
    assert (root / "built-in-the-sprint.md").exists()
    assert len(git(root, "log", "-1", "--format=%P", "main").split()) == 2  # the --no-ff merge
    assert run_id in run_ccpr(root, "runs").stdout


def test_discarding_a_legacy_sprint_reports_the_old_layout_and_closes_no_worktree(tmp_path):
    root, _run_id = _legacy_run(tmp_path)
    (root / "built-in-the-sprint.md").write_text("built\n")
    git(root, "add", "--", "built-in-the-sprint.md")
    git(root, "commit", "-q", "-m", "build in the sprint")
    assert run_ccpr(root, "step", "done", "implement").returncode == 0
    assert run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass", "--non-interactive", "--json").returncode == 0
    decision = json.loads(run_ccpr(root, "status", "--json").stdout)["decisions_open"][0]

    decided = run_ccpr(root, "decide", decision, "discard-sprint", "--json")

    assert decided.returncode == 0, decided.stderr
    payload = json.loads(decided.stdout)
    assert payload["discarded"]["worktree"] is False
    assert payload["discarded"]["branch"] == SPRINT_BRANCH
    assert "worktree_close" not in payload
    assert any(
        note.startswith(f"with the files provider these items live on {SPRINT_BRANCH}")
        for note in payload["discarded"]["notes"]
    )


def test_discarding_a_legacy_sprint_prints_the_checked_out_headline_and_no_worktree_lines(tmp_path):
    root, _run_id = _legacy_run(tmp_path)
    (root / "built-in-the-sprint.md").write_text("built\n")
    git(root, "add", "--", "built-in-the-sprint.md")
    git(root, "commit", "-q", "-m", "build in the sprint")
    assert run_ccpr(root, "step", "done", "implement").returncode == 0
    assert run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass", "--non-interactive", "--json").returncode == 0
    decision = json.loads(run_ccpr(root, "status", "--json").stdout)["decisions_open"][0]

    decided = run_ccpr(root, "decide", decision, "discard-sprint")

    assert decided.returncode == 0, decided.stderr
    assert "discarded: 'main' is checked out and got no new commit" in decided.stdout
    assert "its worktree was removed" not in decided.stdout
    assert "removed worktree" not in decided.stdout and "kept branch" not in decided.stdout
