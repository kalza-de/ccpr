"""Tests for `ccpr runs` / `ccpr runs start` / `ccpr runs select`."""

import json

from _cli_engine_test_helpers import make_project, run_ccpr


def test_runs_with_no_open_runs_prints_a_friendly_message(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "runs")

    assert result.returncode == 0
    assert "no open runs" in result.stdout.lower()


def test_runs_start_unknown_playbook_exits_one(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "runs", "start", "does-not-exist")

    assert result.returncode == 1
    assert "does-not-exist" in result.stderr


def test_runs_start_and_list_shows_the_new_run(tmp_path):
    project_root = make_project(tmp_path)

    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json")
    assert started.returncode == 0
    run_id = json.loads(started.stdout)["run"]

    listed = run_ccpr(project_root, "runs", "--json")
    assert listed.returncode == 0
    open_runs = json.loads(listed.stdout)["open"]
    assert [r["run"] for r in open_runs] == [run_id]


def test_runs_select_without_session_env_is_a_usage_error(tmp_path):
    project_root = make_project(tmp_path)
    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json")
    run_id = json.loads(started.stdout)["run"]

    result = run_ccpr(project_root, "runs", "select", run_id)

    assert result.returncode == 2
    assert "CCPR_SESSION_ID" in result.stderr


def test_runs_select_binds_the_session_to_an_existing_run(tmp_path):
    import os

    project_root = make_project(tmp_path)
    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json")
    run_id = json.loads(started.stdout)["run"]
    env = dict(os.environ, CCPR_SESSION_ID="select-test-session")

    result = run_ccpr(project_root, "runs", "select", run_id, "--json", env=env)

    assert result.returncode == 0

    status = run_ccpr(project_root, "status", "--json", env=env)
    assert json.loads(status.stdout)["run"] == run_id


def test_runs_select_with_an_unknown_run_id_is_a_clean_engine_error(tmp_path):
    import os

    project_root = make_project(tmp_path)
    env = dict(os.environ, CCPR_SESSION_ID="select-test-session-2")

    result = run_ccpr(project_root, "runs", "select", "does-not-exist", env=env)

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert "does-not-exist" in result.stderr


def test_runs_start_binds_the_session_when_env_var_present(tmp_path, monkeypatch):
    import os

    project_root = make_project(tmp_path)
    env = dict(os.environ, CCPR_SESSION_ID="session-abc-123")

    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json", env=env)
    assert started.returncode == 0
    run_id = json.loads(started.stdout)["run"]

    # A second run started under a *different* session must not steal
    # the binding -- status for the first session still resolves to
    # its own bound run, not the ambiguity error a second open run
    # would otherwise trigger.
    other_env = dict(env, CCPR_SESSION_ID="session-xyz-789")
    run_ccpr(project_root, "runs", "start", "bugfix", env=other_env)

    status = run_ccpr(project_root, "status", "--json", env=env)
    assert status.returncode == 0
    assert json.loads(status.stdout)["run"] == run_id


def test_runs_start_mid_flow_requires_a_reason(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "runs", "start", "bugfix", "--at-phase", "fix")

    assert result.returncode == 1
    assert "reason" in result.stderr.lower()


def test_runs_start_mid_flow_with_reason_starts_at_the_given_phase(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(
        project_root,
        "runs",
        "start",
        "bugfix",
        "--at-phase",
        "fix",
        "--reason",
        "already triaged manually",
        "--json",
    )

    assert result.returncode == 0
    assert json.loads(result.stdout)["phase"] == "fix"
