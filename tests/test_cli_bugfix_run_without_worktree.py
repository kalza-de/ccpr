"""A `bugfix` run that was started before the recipe set `worktree: true` (its run file has no worktree) walks
through the shipped recipe's `landing` phase and closes at its definition of done without a merge.
"""

import json

from _bugfix_recipe_test_helpers import (
    finish_retro_phase,
    judge,
    make_real_project,
    reach_fix_phase,
    reach_retro_phase,
)
from _cli_engine_test_helpers import ccpr_data_dir, git, run_ccpr, run_step_done
from _run_worktree_test_helpers import branches, commits

DOD_ARGS = ("gate", "--judge", "dod[0]=pass", "--judge", "dod[2]=pass", "--non-interactive", "--json")


def _start_under_the_recipe_of_before_the_upgrade(root):
    """Start a bugfix run with a recipe copy that has no `worktree: true`, then put the shipped recipe back."""
    recipe = ccpr_data_dir(root) / "recipes" / "bugfix.md"
    shipped = recipe.read_text(encoding="utf-8")
    old = shipped.replace("worktree: true\n", "")
    assert old != shipped
    recipe.write_text(old, encoding="utf-8")
    started = run_ccpr(root, "runs", "start", "bugfix", "--json")
    recipe.write_text(shipped, encoding="utf-8")
    assert started.returncode == 0, started.stderr
    return json.loads(started.stdout)["run"]


def test_a_bugfix_run_started_without_a_worktree_passes_the_landing_phase_and_closes_without_a_merge(tmp_path):
    root = make_real_project(tmp_path)
    run_id = _start_under_the_recipe_of_before_the_upgrade(root)
    assert not (root.parent / "project.worktrees" / run_id).exists()
    reach_fix_phase(root, run_id)
    reach_retro_phase(root, run_id)
    finish_retro_phase(root, run_id)

    landed = run_ccpr(root, "runs", "land", "--json")
    assert landed.returncode == 0, landed.stderr
    assert json.loads(landed.stdout)["merged"] is False
    assert run_step_done(root, "land").returncode == 0
    landing_gate = judge(root, "exit[1]")
    assert landing_gate.returncode == 0, landing_gate.stdout
    criteria = {c["id"]: c for c in json.loads(landing_gate.stdout)["criteria"]}
    assert criteria["exit[0]"]["status"] == "pass"
    assert f"run {run_id} has no worktree, so there is nothing to land" in criteria["exit[0]"]["detail"]

    closed = run_ccpr(root, *DOD_ARGS)

    assert closed.returncode == 0, closed.stdout
    report = json.loads(closed.stdout)
    assert report["verdict"] == "passed" and report["closed"] is True
    assert not report.get("worktree_close")
    assert not any(subject.startswith("Merge branch") for subject, _ in commits(root))
    assert not [b for b in branches(root) if b.startswith("run/")]
    assert git(root, "status", "--porcelain").strip() == ""
