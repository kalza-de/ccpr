"""Tests for `ccpr runs` / `ccpr runs start` / `ccpr runs select`."""

import json

from _cli_engine_test_helpers import make_project, run_ccpr


def test_runs_with_no_open_runs_prints_a_friendly_message(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "runs")

    assert result.returncode == 0
    assert "no open runs" in result.stdout.lower()


def test_runs_start_unknown_recipe_exits_one(tmp_path):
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


def _add_item(project_root, item_type):
    result = run_ccpr(
        project_root, "item", "add", "--title", f"a {item_type}", "--type", item_type, "--priority", "medium", "--json"
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["fields"]["id"]


def test_runs_bind_attaches_the_item_to_the_single_open_run(tmp_path):
    project_root = make_project(tmp_path)
    started = run_ccpr(project_root, "runs", "start", "planning-later", "--json")
    assert started.returncode == 0, started.stderr
    run_id = json.loads(started.stdout)["run"]
    epic_id = _add_item(project_root, "epic")

    result = run_ccpr(project_root, "runs", "bind", epic_id, "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["work_item"] == epic_id
    listed = json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"]
    assert [(r["run"], r["work_item"]) for r in listed] == [(run_id, epic_id)]
    shown = json.loads(run_ccpr(project_root, "item", "show", epic_id, "--json").stdout)
    assert shown["fields"]["state"] == "in-progress"


def test_runs_bind_accepts_an_explicit_run(tmp_path):
    project_root = make_project(tmp_path)
    first = json.loads(run_ccpr(project_root, "runs", "start", "planning-later", "--json").stdout)["run"]
    run_ccpr(project_root, "runs", "start", "planning-later")
    epic_id = _add_item(project_root, "epic")

    result = run_ccpr(project_root, "runs", "bind", epic_id, "--run", first, "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["run"] == first


def test_runs_bind_is_refused_for_a_recipe_without_mode_later(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")
    item_id = _add_item(project_root, "bug")

    result = run_ccpr(project_root, "runs", "bind", item_id)

    assert result.returncode == 1
    assert "later" in result.stderr
    assert "Traceback" not in result.stderr


def test_runs_bind_twice_is_a_clean_engine_error(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "planning-later")
    run_ccpr(project_root, "runs", "bind", _add_item(project_root, "epic"))

    result = run_ccpr(project_root, "runs", "bind", _add_item(project_root, "epic"))

    assert result.returncode == 1
    assert "already" in result.stderr


def test_runs_bind_of_the_same_item_again_succeeds(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "planning-later")
    epic_id = _add_item(project_root, "epic")
    assert run_ccpr(project_root, "runs", "bind", epic_id).returncode == 0

    result = run_ccpr(project_root, "runs", "bind", epic_id, "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["work_item"] == epic_id


def test_runs_bind_with_an_unknown_item_is_a_clean_engine_error(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "planning-later")

    result = run_ccpr(project_root, "runs", "bind", "NOPE-1")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr


def test_runs_bind_without_an_open_run_is_a_clean_error(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "runs", "bind", "EPIC-1")

    assert result.returncode != 0
    assert "no open run" in result.stderr
    assert "Traceback" not in result.stderr


def test_runs_bind_turns_an_unexpected_failure_into_a_clean_engine_error(tmp_path, monkeypatch, capsys):
    from ccpr.commands import runs_cmd
    from ccpr.engine import runs as runs_mod

    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "planning-later")

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated crash under a race")

    monkeypatch.setattr(runs_mod, "bind_work_item", _boom)

    code = runs_cmd.run(["bind", "EPIC-1", "--project", str(project_root)], project_root / ".ccpr")

    err = capsys.readouterr().err
    assert code == 1
    assert "simulated crash under a race" in err
    assert "Traceback" not in err


def test_parallel_runs_bind_processes_leave_one_winner_and_a_readable_run(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "planning-later")
    epic_ids = [_add_item(project_root, "epic") for _ in range(3)]

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda i: run_ccpr(project_root, "runs", "bind", i), epic_ids))

    assert sorted(r.returncode for r in results) == [0, 1, 1]
    assert all("Traceback" not in r.stderr for r in results)
    listed = json.loads(run_ccpr(project_root, "runs", "--json").stdout)
    assert listed["issues"] == []
    winner = listed["open"][0]["work_item"]
    assert winner in epic_ids
    states = {i: json.loads(run_ccpr(project_root, "item", "show", i, "--json").stdout)["fields"]["state"] for i in epic_ids}
    assert [i for i, s in states.items() if s == "in-progress"] == [winner]
    assert run_ccpr(project_root, "status").returncode == 0


def _add_in_progress_bug(project_root):
    result = run_ccpr(
        project_root, "item", "add", "--title", "a bug", "--type", "bug", "--priority", "medium",
        "--state", "in-progress", "--json",
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["fields"]["id"]


def test_runs_start_on_an_item_nobody_here_works_on_needs_a_human_and_writes_nothing(tmp_path):
    project_root = make_project(tmp_path)
    item_id = _add_in_progress_bug(project_root)

    result = run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", item_id)

    assert result.returncode == 4
    assert item_id in result.stderr
    assert "in-progress" in result.stderr
    assert "human must confirm" in result.stderr
    assert "--take-over" in result.stderr
    assert "Traceback" not in result.stderr
    assert "no open runs" in run_ccpr(project_root, "runs").stdout


def test_runs_start_with_take_over_starts_on_that_item(tmp_path):
    project_root = make_project(tmp_path)
    item_id = _add_in_progress_bug(project_root)

    result = run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", item_id, "--take-over", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["work_item"] == item_id
