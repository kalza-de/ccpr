"""A closed run is history: `status` shows it as closed without a next action,
`next` and the step commands refuse it (IC-122)."""

import json

from _cli_engine_test_helpers import make_project, run_ccpr


def _closed_run(tmp_path):
    project_root = make_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)["run"]
    assert run_ccpr(project_root, "step", "done", "investigate").returncode == 0
    assert run_ccpr(project_root, "outcome", "not_reproducible").returncode == 0
    assert run_ccpr(project_root, "gate", "--judge", "exit[0]=pass").returncode == 0
    return project_root, run_id


def test_status_of_a_closed_run_says_closed_and_offers_no_next_action(tmp_path):
    project_root, run_id = _closed_run(tmp_path)

    result = run_ccpr(project_root, "status", "--run", run_id, "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "closed"
    assert payload["next_action"] is None
    text = run_ccpr(project_root, "status", "--run", run_id)
    assert text.returncode == 0, text.stderr
    assert "status: closed" in text.stdout


def test_next_and_the_step_commands_refuse_a_closed_run(tmp_path):
    project_root, run_id = _closed_run(tmp_path)

    for command in (("next",), ("step", "done", "investigate"), ("outcome", "bug")):
        result = run_ccpr(project_root, *command, "--run", run_id)

        assert result.returncode == 1, (command, result.stdout)
        assert "not open" in result.stderr
        assert "Traceback" not in result.stderr
