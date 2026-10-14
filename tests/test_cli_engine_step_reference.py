"""A run walks a phase whose manifest reuses steps of another phase
(`<phase-id>/<step-id>`), and `ccpr check` flags a broken reference."""

import json

from _cli_engine_test_helpers import ccpr_data_dir, REPO_ROOT, make_project, run_ccpr

SOURCE = REPO_ROOT / "tests" / "fixtures" / "resolver" / "step_reference"


def _start(tmp_path):
    project_root = make_project(tmp_path, source_root=SOURCE)
    assert run_ccpr(project_root, "runs", "start", "sample").returncode == 0
    return project_root


def test_next_names_the_qualified_steps_and_their_documents(tmp_path):
    project_root = _start(tmp_path)
    assert run_ccpr(project_root, "step", "done", "implement").returncode == 0

    result = run_ccpr(project_root, "next", "--json")

    assert result.returncode == 0, result.stderr
    assert "audit/check" in result.stdout and "audit/second" in result.stdout
    assert str(ccpr_data_dir(project_root) / "phases" / "audit/check.md") in result.stdout


def test_status_shows_the_qualified_steps_with_their_agents(tmp_path):
    project_root = _start(tmp_path)
    run_ccpr(project_root, "step", "done", "implement")

    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)

    assert status["next_action"]["steps"] == ["audit/check", "audit/second"]
    assert status["next_action"]["agents"] == {"audit/check": "reviewer", "audit/second": "reviewer"}


def test_step_done_takes_the_qualified_id_and_the_gate_proceeds(tmp_path):
    project_root = _start(tmp_path)

    for step_id in ("implement", "audit/check"):
        assert run_ccpr(project_root, "step", "done", step_id).returncode == 0
    result = run_ccpr(project_root, "step", "done", "audit/second", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["steps_done"] == ["implement", "audit/check", "audit/second"]
    gate = run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass", "--json")
    assert gate.returncode == 0, gate.stderr
    assert json.loads(gate.stdout)["verdict"] == "passed"


def test_step_done_rejects_a_reference_that_is_not_part_of_the_phase(tmp_path):
    project_root = _start(tmp_path)

    result = run_ccpr(project_root, "step", "done", "audit/missing")

    assert result.returncode == 1
    assert "audit/missing" in result.stderr


def test_check_flags_a_broken_step_reference(tmp_path):
    project_root = make_project(tmp_path, source_root=SOURCE)
    manifest = ccpr_data_dir(project_root) / "phases" / "build" / "manifest.md"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace("audit/second", "audit/gone"), encoding="utf-8")

    result = run_ccpr(project_root, "check")

    assert result.returncode == 1
    assert "audit/gone" in result.stdout
