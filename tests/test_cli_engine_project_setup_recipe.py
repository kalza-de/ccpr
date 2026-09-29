"""End-to-end: resolve and walk the real, shipped `project-setup`
recipe (IC-29) -- not a fixture copy -- through the real `bin/ccpr`
entry point as a subprocess, mirroring
test_cli_engine_tutor_recipe.py's approach for `tutor`.
"""

import json

from _cli_engine_test_helpers import DEFAULT_CONFIG, REPO_ROOT, make_project, run_ccpr


def _make_real_project(tmp_path, *, config=DEFAULT_CONFIG):
    return make_project(tmp_path, config=config, source_root=REPO_ROOT)


def test_project_setup_recipe_walks_start_to_close_via_the_cli(tmp_path):
    project_root = _make_real_project(tmp_path)

    started = run_ccpr(project_root, "runs", "start", "project-setup", "--json")
    assert started.returncode == 0, started.stderr
    run_state = json.loads(started.stdout)
    assert run_state["recipe"] == "project-setup"
    assert run_state["phase"] == "setup"

    next_action = run_ccpr(project_root, "next", "--json")
    assert next_action.returncode == 0
    assert json.loads(next_action.stdout) == {
        "run": run_state["run"],
        "type": "run_steps",
        "phase": "setup",
        "steps": ["detect"],
        "agents": {"detect": "orchestrator"},
        "documents": {"detect": ".ccpr/phases/setup/detect.md"},
        "constraints": {},
    }

    for step_id in ("detect", "ask", "write", "check"):
        step_done = run_ccpr(project_root, "step", "done", step_id)
        assert step_done.returncode == 0, step_done.stderr

    # The phase itself has no exit criteria (`exit: []`) -- the gate
    # passes trivially and the run moves straight to the recipe's
    # definition of done.
    gate = run_ccpr(project_root, "gate", "--json")
    assert gate.returncode == 0, gate.stderr
    report = json.loads(gate.stdout)
    assert report["scope"] == "phase"
    assert report["criteria"] == []
    assert report["verdict"] == "passed"

    dod_due = run_ccpr(project_root, "status", "--json")
    assert dod_due.returncode == 0
    assert json.loads(dod_due.stdout)["next_action"]["type"] == "dod_due"

    # dod[0] is the "ccpr.config.yml exists" artifact criterion --
    # machine-checked, already satisfied by the harness-provided config
    # file, so it needs no --judge. dod[1]/dod[2] are the two manual
    # criteria (self-test green, human confirmed the summary).
    preview = run_ccpr(project_root, "gate", "--non-interactive", "--json")
    assert preview.returncode == 0  # still pending, not failed -- nothing judged yet
    preview_report = json.loads(preview.stdout)
    assert preview_report["verdict"] is None
    statuses = {c["id"]: c["status"] for c in preview_report["criteria"]}
    assert statuses["dod[0]"] == "pass"
    assert statuses["dod[1]"] == "pending"
    assert statuses["dod[2]"] == "pending"

    closed = run_ccpr(
        project_root,
        "gate",
        "--judge",
        "dod[1]=pass",
        "--judge",
        "dod[2]=pass",
        "--non-interactive",
        "--json",
    )
    assert closed.returncode == 0, closed.stderr
    assert json.loads(closed.stdout)["verdict"] == "passed"

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []


def test_project_setup_recipe_rejects_a_work_item(tmp_path):
    # project-setup.md declares `work_item: { mode: none }` -- generic
    # engine behaviour, exercised here against the real recipe.
    project_root = _make_real_project(tmp_path)

    result = run_ccpr(project_root, "runs", "start", "project-setup", "--work-item", "SOME-1")

    assert result.returncode == 1
    assert "work item" in (result.stdout + result.stderr).lower()

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []
