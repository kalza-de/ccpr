"""The shipped `bugfix` recipe's `fix` phase with its shared `test-env` steps: a change to `ccpr.config.yml`
made there does not fail the gate, and a run started before the steps existed is offered them.
"""

import json

from _bugfix_recipe_test_helpers import do_test_env_steps, judge, make_real_project, reach_fix_phase
from _cli_engine_test_helpers import run_ccpr, run_step_done
from _run_worktree_test_helpers import commit_file, worktree_of


def _start_bugfix(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)["run"]
    reach_fix_phase(project_root, run_id)
    return project_root, run_id


def test_the_fix_gate_passes_unchanged_when_ccpr_config_changed_in_the_fix_phase(tmp_path):
    project_root, run_id = _start_bugfix(tmp_path)
    do_test_env_steps(project_root, run_id)
    assert run_step_done(project_root, "implement").returncode == 0
    worktree = worktree_of(project_root, run_id)
    config_text = (worktree / "ccpr.config.yml").read_text(encoding="utf-8")
    commit_file(worktree, "ccpr.config.yml", config_text + "\n# set by test-env/configure\n", "configure the tests")

    gate = judge(project_root, "exit[1]")

    report = json.loads(gate.stdout)
    unchanged = [c for c in report["criteria"] if c["id"] == "unchanged"]
    assert [c["status"] for c in unchanged] == ["pass"], report
    assert report["verdict"] == "passed"


def test_a_run_whose_implement_step_is_done_is_offered_the_test_env_steps(tmp_path):
    project_root, run_id = _start_bugfix(tmp_path)
    assert run_ccpr(project_root, "step", "done", "implement").returncode == 0

    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)

    assert status["next_action"]["steps"] == ["test-env/ensure"]
    assert status["next_action"]["agents"] == {"test-env/ensure": "devops"}

    record = project_root / f".ccpr-docs/test-env/{run_id}-test-env.md"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("present\n", encoding="utf-8")
    assert run_step_done(project_root, "test-env/ensure").returncode == 0
    after_ensure = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    assert after_ensure["next_action"]["steps"] == ["test-env/configure"]
