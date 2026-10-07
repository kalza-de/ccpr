"""A closed run is history: `status` shows it as closed without a next action,
`next` and the step commands refuse it (IC-122)."""

import json
import subprocess

from _cli_engine_test_helpers import make_project, run_ccpr


def _closed_run(tmp_path):
    project_root = make_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)["run"]
    assert run_ccpr(project_root, "step", "done", "investigate").returncode == 0
    assert run_ccpr(project_root, "outcome", "not_reproducible").returncode == 0
    assert run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass").returncode == 0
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


def _rewrite_and_commit(project_root, run_id, old, new, *, commit):
    path = project_root / ".ccpr-state" / "runs" / f"{run_id}.md"
    path.write_text(path.read_text().replace(old, new, 1))
    if commit:
        subprocess.run(
            ["git", "-C", str(project_root), "commit", "-q", "-m", "chore(ccpr): hand edit", "--", str(path)], check=True
        )


def test_no_open_run_and_a_committed_closed_run_file_that_fails_validation_is_still_nothing_to_do(tmp_path):
    project_root, run_id = _closed_run(tmp_path)
    _rewrite_and_commit(project_root, run_id, "iteration: 0", "iteration: -1", commit=True)

    result = run_ccpr(project_root, "status")

    assert result.returncode == 3, result.stderr
    assert "no open run" in result.stderr


def test_no_open_run_and_an_open_run_file_that_cannot_be_trusted_is_an_engine_error(tmp_path):
    project_root = make_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)["run"]
    _rewrite_and_commit(project_root, run_id, "gate_attempts: 0", "gate_attempts: 2", commit=False)

    result = run_ccpr(project_root, "status")

    assert result.returncode == 1, result.stderr
    assert "can be trusted" in result.stderr


def test_no_open_run_and_a_committed_open_run_file_that_fails_validation_is_an_engine_error(tmp_path):
    project_root = make_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)["run"]
    _rewrite_and_commit(project_root, run_id, "iteration: 0", "iteration: -1", commit=True)

    result = run_ccpr(project_root, "status")

    assert result.returncode == 1, result.stderr
