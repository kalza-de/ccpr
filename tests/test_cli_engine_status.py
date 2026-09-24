"""Tests for `ccpr status` and `ccpr next` -- the read-only "where does
this run stand" commands, driven through the real `bin/ccpr` entry
point as a subprocess (see `_cli_engine_test_helpers.make_project()`).
"""

from _cli_engine_test_helpers import make_project, run_ccpr


def test_status_with_no_open_run_exits_three(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "status")

    assert result.returncode == 3
    assert "no open run" in (result.stdout + result.stderr).lower()


def test_next_with_no_open_run_exits_three(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "next")

    assert result.returncode == 3


def test_status_after_starting_a_run_shows_the_first_phase(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "status")

    assert result.returncode == 0
    assert "bugfix" in result.stdout
    assert "triage" in result.stdout


def test_status_json_has_the_documented_keys(tmp_path):
    import json

    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "status", "--json")

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    for key in (
        "run",
        "playbook",
        "playbook_version",
        "phase",
        "iteration",
        "team",
        "next_action",
        "decisions_open",
        "conditions_open",
        "last_gate",
        "inbox",
    ):
        assert key in payload, f"missing key {key!r} in {payload!r}"
    assert payload["playbook"] == "bugfix"
    assert payload["phase"] == "triage"


def test_status_with_two_open_runs_is_a_usage_error_asking_for_run_flag(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "status")

    assert result.returncode == 2
    assert "--run" in result.stderr


def test_status_with_explicit_run_flag_disambiguates(tmp_path):
    project_root = make_project(tmp_path)
    first = run_ccpr(project_root, "runs", "start", "bugfix", "--json")
    run_ccpr(project_root, "runs", "start", "bugfix")
    import json

    run_id = json.loads(first.stdout)["run"]

    result = run_ccpr(project_root, "status", "--run", run_id, "--json")

    assert result.returncode == 0
    assert json.loads(result.stdout)["run"] == run_id
