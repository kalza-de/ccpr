"""Every way out that a message about a sprint in its worktree names works: its commands are taken from the message
text printed by the real CLI and run as printed, and the command that was refused then succeeds.
"""

import json
import shutil
import subprocess

from _cli_engine_test_helpers import git, run_ccpr
from _run_worktree_test_helpers import run_named, way_out_commands
from _sprint_worktree_test_helpers import SPRINT_BRANCH, commit_file, started_sprint


def _with_an_open_repeat_decision(tmp_path):
    """`(root, run id, sprint worktree, decision id)`: the sprint's gate passed, the repeat decision is open."""
    root, run_id, wt = started_sprint(tmp_path)
    assert run_ccpr(root, "step", "done", "implement").returncode == 0
    passed = run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass", "--non-interactive", "--json")
    assert passed.returncode == 0, passed.stdout + passed.stderr
    decision = json.loads(run_ccpr(root, "status", "--json").stdout)["decisions_open"][0]
    return root, run_id, wt, decision


def test_decide_on_a_detached_head_names_the_checkout_that_makes_it_work(tmp_path):
    root, _run_id, _wt, decision = _with_an_open_repeat_decision(tmp_path)
    git(root, "checkout", "-q", "--detach")

    refused = run_ccpr(root, "decide", decision, "next-iteration")

    assert refused.returncode == 1
    assert run_named(refused.stderr, "checkout main").returncode == 0
    assert run_ccpr(root, "decide", decision, "next-iteration").returncode == 0


def test_discard_sprint_on_another_branch_is_refused_and_the_way_out_named_makes_it_work(tmp_path):
    root, run_id, wt, decision = _with_an_open_repeat_decision(tmp_path)
    git(root, "checkout", "-q", "-b", "feature/x")
    run_file = root / ".ccpr-state" / "runs" / f"{run_id}.md"
    run_file_before = run_file.read_text()

    refused = run_ccpr(root, "decide", decision, "discard-sprint")

    assert refused.returncode == 1
    assert (
        f"the main checkout is on 'feature/x', not on 'main', the branch the sprint started from -- check it out "
        f"with `git -C {root} checkout main`, then decide again; deciding records the decision on 'main'"
    ) in refused.stderr
    assert run_file.read_text() == run_file_before and wt.is_dir()
    assert run_named(refused.stderr, "checkout main").returncode == 0
    assert run_ccpr(root, "decide", decision, "discard-sprint").returncode == 0


def test_decide_with_a_sprint_worktree_on_another_branch_names_the_switch_that_makes_it_work(tmp_path):
    root, _run_id, wt, decision = _with_an_open_repeat_decision(tmp_path)
    git(wt, "switch", "-q", "-c", "elsewhere")

    refused = run_ccpr(root, "decide", decision, "next-iteration")

    assert refused.returncode == 1 and f"not {SPRINT_BRANCH}" in refused.stderr
    assert run_named(refused.stderr, "switch").returncode == 0
    assert run_ccpr(root, "decide", decision, "next-iteration").returncode == 0


def test_decide_with_a_missing_sprint_worktree_names_the_two_commands_that_restore_it(tmp_path):
    root, _run_id, wt, decision = _with_an_open_repeat_decision(tmp_path)
    git(wt, "switch", "-q", "--detach")
    shutil.rmtree(wt)

    refused = run_ccpr(root, "decide", decision, "next-iteration")

    assert refused.returncode == 1 and "is missing" in refused.stderr
    assert run_named(refused.stderr, "worktree prune").returncode == 0
    assert run_named(refused.stderr, "worktree add").returncode == 0
    assert run_ccpr(root, "decide", decision, "next-iteration").returncode == 0


def test_decide_with_uncommitted_work_in_the_sprint_worktree_names_how_to_commit_it(tmp_path):
    root, _run_id, wt, decision = _with_an_open_repeat_decision(tmp_path)
    (wt / "dirty.txt").write_text("x\n")

    refused = run_ccpr(root, "decide", decision, "next-iteration")

    assert refused.returncode == 1 and "uncommitted changes: dirty.txt" in refused.stderr
    assert run_named(refused.stderr, " add ", paths="dirty.txt").returncode == 0
    assert run_named(refused.stderr, " commit ", message="wip").returncode == 0
    assert run_ccpr(root, "decide", decision, "next-iteration").returncode == 0


def test_decide_with_a_merge_in_progress_in_the_sprint_worktree_names_how_to_finish_or_give_it_up(tmp_path):
    root, _run_id, wt, decision = _with_an_open_repeat_decision(tmp_path)
    commit_file(root, "other.txt", "main moved\n")
    subprocess.run(["git", "-C", str(wt), "merge", "--no-commit", "--no-ff", "main"], capture_output=True, text=True)

    refused = run_ccpr(root, "decide", decision, "next-iteration")

    assert refused.returncode == 1 and "a merge is in progress in" in refused.stderr
    assert run_named(refused.stderr, "merge --abort").returncode == 0
    assert run_ccpr(root, "decide", decision, "next-iteration").returncode == 0


def test_decide_with_a_merge_in_progress_names_the_commit_that_finishes_it(tmp_path):
    root, _run_id, wt, decision = _with_an_open_repeat_decision(tmp_path)
    commit_file(root, "other.txt", "main moved\n")
    subprocess.run(["git", "-C", str(wt), "merge", "--no-commit", "--no-ff", "main"], capture_output=True, text=True)

    refused = run_ccpr(root, "decide", decision, "next-iteration")

    assert refused.returncode == 1 and "a merge is in progress in" in refused.stderr
    assert run_named(refused.stderr, "commit --no-edit").returncode == 0
    assert run_ccpr(root, "decide", decision, "next-iteration").returncode == 0


def test_decide_with_a_conflict_names_ccpr_runs_land_and_deciding_again_works_after_it(tmp_path):
    root, _run_id, wt, decision = _with_an_open_repeat_decision(tmp_path)
    commit_file(wt, "shared.txt", "sprint side\n")
    commit_file(root, "shared.txt", "main side\n")

    refused = run_ccpr(root, "decide", decision, "next-iteration")

    assert refused.returncode == 1 and "conflicts in shared.txt" in refused.stderr
    assert [c for c in way_out_commands(refused.stderr) if c.startswith("ccpr ")] == ["ccpr runs land"]
    conflicted = run_ccpr(root, "runs", "land")  # the command the message names
    assert conflicted.returncode == 1
    (wt / "shared.txt").write_text("resolved\n")
    assert run_named(conflicted.stderr, " add ", files="shared.txt").returncode == 0
    assert run_named(conflicted.stderr, "commit --no-edit").returncode == 0
    assert run_ccpr(root, "runs", "land").returncode == 0
    assert run_ccpr(root, "decide", decision, "next-iteration").returncode == 0


def test_runs_land_on_a_wrong_checkout_names_the_switch_that_makes_it_work(tmp_path):
    root, _run_id, wt, _decision = _with_an_open_repeat_decision(tmp_path)
    git(wt, "switch", "-q", "-c", "elsewhere")

    refused = run_ccpr(root, "runs", "land")

    assert refused.returncode == 1
    assert run_named(refused.stderr, "switch").returncode == 0
    assert run_ccpr(root, "runs", "land").returncode == 0


def test_discard_sprint_with_uncommitted_work_names_the_command_that_removes_the_worktree(tmp_path):
    root, _run_id, wt, decision = _with_an_open_repeat_decision(tmp_path)
    (wt / "wip.txt").write_text("unfinished\n")

    discarded = run_ccpr(root, "decide", decision, "discard-sprint")

    assert discarded.returncode == 0, discarded.stderr
    assert f"left the worktree {wt.resolve()}" in discarded.stdout
    assert run_named(discarded.stdout, "worktree remove --force").returncode == 0
    assert not wt.exists()
    assert run_named(discarded.stdout, "branch -D").returncode == 0


def test_abandon_during_a_sprint_names_the_command_that_deletes_the_kept_branch(tmp_path):
    root, run_id, wt = started_sprint(tmp_path)

    abandoned = run_ccpr(root, "runs", "abandon", run_id, "--reason", "no longer needed")

    assert abandoned.returncode == 0, abandoned.stderr
    assert f"removed worktree {wt.resolve()}" in abandoned.stdout
    assert f"kept branch {SPRINT_BRANCH}" in abandoned.stdout
    assert run_named(abandoned.stdout, "branch -D").returncode == 0
    assert git(root, "branch", "--list", SPRINT_BRANCH).strip() == ""
