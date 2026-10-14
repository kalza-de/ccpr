"""End-to-end: resolve and walk the real, shipped `tutor` recipe
(IC-27) -- not a fixture copy -- through the real `python -m ccpr` entry
point as a subprocess.

Unlike every other `test_cli_engine_*` module, the ccpr copy
built here (`_make_real_project()`, `make_project(source_root=
SHIPPED_DATA_ROOT)`) copies the shipped data under `src/ccpr/data/`
(`agents/`, `recipes/` and `phases/`), not `tests/fixtures/engine_cli/`'s fixture set
-- so a regression in the actual shipped `tutor` files themselves (not
just in engine behaviour) would fail these tests.
"""

import json

from _cli_engine_test_helpers import DEFAULT_CONFIG, SHIPPED_DATA_ROOT, ccpr_data_dir, make_project, run_ccpr


def _make_real_project(tmp_path, *, config=DEFAULT_CONFIG):
    return make_project(tmp_path, config=config, source_root=SHIPPED_DATA_ROOT)


def test_tutor_recipe_walks_start_to_close_via_the_cli(tmp_path):
    project_root = _make_real_project(tmp_path)

    started = run_ccpr(project_root, "runs", "start", "tutor", "--json")
    assert started.returncode == 0
    run_state = json.loads(started.stdout)
    assert run_state["recipe"] == "tutor"
    assert run_state["phase"] == "explain"

    # The explain step is performed by the orchestrator itself -- no
    # subagent launch -- but the engine's next-action computation
    # still surfaces it as a due step like any other.
    next_action = run_ccpr(project_root, "next", "--json")
    assert next_action.returncode == 0
    assert json.loads(next_action.stdout) == {
        "run": run_state["run"],
        "type": "run_steps",
        "phase": "explain",
        "steps": ["explain"],
        "agents": {"explain": "orchestrator"},
        "documents": {"explain": str(ccpr_data_dir(project_root) / "phases" / "explain/explain.md")},
        "constraints": {},
    }

    status = run_ccpr(project_root, "status")
    assert status.returncode == 0
    assert "team: (none) + core pack" in status.stdout
    assert "explain (orchestrator)" in status.stdout

    step_done = run_ccpr(project_root, "step", "done", "explain")
    assert step_done.returncode == 0

    # Nothing changed in the working tree -- the read-only criterion
    # (the mechanical enforcement of "no changes to production code")
    # passes, and with no other exit criteria the gate auto-records a
    # passing verdict and advances straight to the recipe's DoD.
    gate = run_ccpr(project_root, "gate", "--json")
    assert gate.returncode == 0
    report = json.loads(gate.stdout)
    assert report["scope"] == "phase"
    [criterion] = report["criteria"]
    assert criterion["id"] == "read-only"
    assert criterion["status"] == "pass"
    assert report["verdict"] == "passed"

    dod_due = run_ccpr(project_root, "status", "--json")
    assert dod_due.returncode == 0
    assert json.loads(dod_due.stdout)["next_action"]["type"] == "dod_due"

    # dod[0] is a manual criterion ("User confirms the concept is
    # understood") -- judged explicitly and non-interactively, as a
    # headless CLI walk-through (this test) must.
    closed = run_ccpr(project_root, "gate-manual", "--judge", "dod[0]=pass", "--non-interactive", "--json")
    assert closed.returncode == 0
    assert json.loads(closed.stdout)["verdict"] == "passed"

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []


def test_tutor_recipe_read_only_gate_fails_when_a_tracked_file_changes(tmp_path):
    project_root = _make_real_project(tmp_path)

    run_ccpr(project_root, "runs", "start", "tutor")
    run_ccpr(project_root, "step", "done", "explain")

    # Simulate the orchestrator breaking the "no changes to production
    # code" rule: a tracked source file, not anything under
    # `.ccpr-state/`, is modified while the read-only phase is open.
    (project_root / "ccpr.config.yml").write_text(DEFAULT_CONFIG + "\n", encoding="utf-8")

    gate = run_ccpr(project_root, "gate", "--non-interactive", "--json")

    assert gate.returncode == 1
    report = json.loads(gate.stdout)
    [criterion] = report["criteria"]
    assert criterion["id"] == "read-only"
    assert criterion["status"] == "fail"
    assert report["verdict"] == "failed"


def test_tutor_recipe_rejects_a_work_item(tmp_path):
    # tutor.md declares `work_item: { mode: none }` -- generic engine
    # behaviour (`ccpr.engine.runs._enforce_work_item_mode`), exercised
    # here against the real recipe rather than a fixture.
    project_root = _make_real_project(tmp_path)

    result = run_ccpr(project_root, "runs", "start", "tutor", "--work-item", "SOME-1")

    assert result.returncode == 1
    assert "work item" in (result.stdout + result.stderr).lower()

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []
