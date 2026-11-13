"""The review range and the landing of a sprint in its worktree through the real CLI: `ccpr status` reads
`main..sprint/<name>`, so a base that moved after `sprint start` and was merged in by `ccpr runs land` (ADR 0013,
case 3) is not in it; `ccpr runs land` merges the base branch into the sprint branch in the sprint worktree.
"""

import json

from _cli_engine_test_helpers import git, run_ccpr
from _sprint_worktree_test_helpers import SPRINT_BRANCH, commit_file, started_sprint


def _status(root, *args):
    result = run_ccpr(root, "status", "--json", *args)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_status_names_the_sprint_branch_against_the_base_branch_as_the_review_range(tmp_path):
    root, _run_id, sprint_wt = started_sprint(tmp_path)
    commit_file(sprint_wt, "built.txt", "built in the sprint\n", "feat: built")

    status = _status(root)

    assert status["review_range"] == {"base": "refs/heads/main", "head": f"refs/heads/{SPRINT_BRANCH}"}
    assert git(root, "log", "--format=%s", "refs/heads/main..refs/heads/" + SPRINT_BRANCH).splitlines() == [
        "feat: built"
    ]
    assert "review_range_error" not in status


def test_a_sprint_whose_base_moved_has_a_range_without_the_commit_the_landing_brought_in(tmp_path):
    root, _run_id, sprint_wt = started_sprint(tmp_path)
    own = commit_file(sprint_wt, "built.txt", "built in the sprint\n", "feat: built")
    moved = commit_file(root, "base-code.txt", "the base moved\n", "feat: the base moved")

    landed = run_ccpr(root, "runs", "land", "--json")
    assert landed.returncode == 0, landed.stderr
    assert json.loads(landed.stdout)["merged"] is True
    review_range = _status(root)["review_range"]

    commits = git(root, "log", "--format=%H", f"{review_range['base']}..{review_range['head']}").split()
    assert own in commits and moved not in commits
    assert git(root, "diff", "--name-only", f"{review_range['base']}...{review_range['head']}").split() == [
        "built.txt"
    ]


def test_ccpr_runs_land_prints_the_sprint_worktree_and_the_merge_in_plain_text(tmp_path):
    root, _run_id, sprint_wt = started_sprint(tmp_path)
    commit_file(root, "base-code.txt", "the base moved\n", "feat: the base moved")

    landed = run_ccpr(root, "runs", "land")

    assert landed.returncode == 0, landed.stderr
    assert f"worktree: {sprint_wt.resolve()}" in landed.stdout
    assert f"merged main into {SPRINT_BRANCH}: " in landed.stdout
    assert (sprint_wt / "base-code.txt").exists()


def test_ccpr_runs_land_in_a_sprint_that_is_up_to_date_says_nothing_to_merge(tmp_path):
    root, _run_id, _sprint_wt = started_sprint(tmp_path)

    landed = run_ccpr(root, "runs", "land")

    assert landed.returncode == 0, landed.stderr
    assert f"nothing to merge: main has no change that {SPRINT_BRANCH} lacks" in landed.stdout


def test_a_conflict_with_the_base_branch_exits_1_and_names_the_open_merge_in_the_sprint_worktree(tmp_path):
    root, _run_id, sprint_wt = started_sprint(tmp_path)
    commit_file(sprint_wt, "shared.txt", "sprint side\n")
    commit_file(root, "shared.txt", "main side\n")

    landed = run_ccpr(root, "runs", "land")

    assert landed.returncode == 1
    assert f"merging main into {SPRINT_BRANCH} conflicts in shared.txt" in landed.stderr
    assert f"the merge is left open in {sprint_wt.resolve()}" in landed.stderr
