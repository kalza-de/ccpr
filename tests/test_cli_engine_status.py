"""Tests for `ccpr status` and `ccpr next` -- the read-only "where does
this run stand" commands, driven through the real `python -m ccpr` entry
point as a subprocess (see `_cli_engine_test_helpers.make_project()`).
"""

from _cli_engine_test_helpers import ccpr_data_dir, make_project, run_ccpr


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
        "recipe",
        "recipe_version",
        "phase",
        "iteration",
        "iteration_base",
        "run_base",
        "team",
        "next_action",
        "decisions_open",
        "deferred_items",
        "last_gate",
        "inbox",
    ):
        assert key in payload, f"missing key {key!r} in {payload!r}"
    assert payload["recipe"] == "bugfix"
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


def test_status_with_an_unknown_run_id_is_a_clean_engine_error(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "status", "--run", "does-not-exist")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr


def test_status_with_a_corrupted_last_seen_marker_is_a_clean_engine_error(tmp_path):
    # inbox.counts() (folded into status's payload) raises ValueError
    # for a malformed last-seen marker -- must surface as exit 1 +
    # message, never an uncaught traceback.
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")
    marker_path = project_root / ".git" / "ccpr" / "inbox-last-seen"
    marker_path.parent.mkdir(parents=True, exist_ok=True)
    marker_path.write_text("not-a-timestamp", encoding="utf-8")

    result = run_ccpr(project_root, "status")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr


def test_next_json_names_the_step_document_and_its_constraints(tmp_path):
    import json

    from _cli_engine_test_helpers import SHIPPED_DATA_ROOT

    project_root = make_project(tmp_path, source_root=SHIPPED_DATA_ROOT)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "next", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["type"] == "run_steps"
    assert payload["documents"] == {"reproduce": str(ccpr_data_dir(project_root) / "phases" / "triage/reproduce.md")}
    assert any("only output" in c for c in payload["constraints"]["reproduce"])


def test_next_json_omits_constraints_for_a_step_that_has_none(tmp_path):
    import json

    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    payload = json.loads(run_ccpr(project_root, "next", "--json").stdout)

    assert payload["documents"] == {
        "investigate": str(ccpr_data_dir(project_root) / "phases" / "triage/investigate.md")
    }
    assert payload["constraints"] == {}


def test_next_text_shows_the_step_document_path(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "next")

    assert str(ccpr_data_dir(project_root) / "phases" / "triage/investigate.md") in result.stdout


# -- stale and missing session bindings -------------------------------------


def _session_env(session_id):
    import os

    return dict(os.environ, CCPR_SESSION_ID=session_id)


def _start_run(project_root, session_id=None):
    import json

    env = _session_env(session_id) if session_id else None
    return json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json", env=env).stdout)["run"]


def _team_decision(project_root, session_id, agent):
    from ccpr.hooks.team import decide

    payload = {
        "session_id": session_id,
        "hook_event_name": "PreToolUse",
        "tool_name": "Task",
        "tool_input": {"subagent_type": agent},
        "cwd": str(project_root),
    }
    return decide(payload, data_root=ccpr_data_dir(project_root), env={})


def _bound(project_root, session_id):
    from ccpr.engine import bindings

    return bindings.bound_run(project_root, session_id)


def test_a_fresh_session_is_bound_to_the_one_open_run_by_a_cli_command(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start_run(project_root)
    assert not _team_decision(project_root, "fresh-session", "dev").allowed

    result = run_ccpr(project_root, "status", env=_session_env("fresh-session"))

    assert result.returncode == 0
    assert _bound(project_root, "fresh-session") == run_id
    assert _team_decision(project_root, "fresh-session", "dev").allowed


def test_an_explicit_run_flag_does_not_bind_the_session(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start_run(project_root)

    run_ccpr(project_root, "status", "--run", run_id, env=_session_env("explicit-session"))

    assert _bound(project_root, "explicit-session") is None


def test_without_a_session_id_nothing_is_bound(tmp_path):
    from ccpr.engine import bindings

    project_root = make_project(tmp_path)
    _start_run(project_root)
    env = _session_env("unused")
    del env["CCPR_SESSION_ID"]

    result = run_ccpr(project_root, "status", env=env)

    assert result.returncode == 0
    assert not bindings.binding_dir(project_root).exists() or not list(bindings.binding_dir(project_root).iterdir())


def test_several_open_runs_stay_an_error_and_bind_nothing(tmp_path):
    project_root = make_project(tmp_path)
    _start_run(project_root, "first-session")
    _start_run(project_root, "second-session")

    result = run_ccpr(project_root, "status", env=_session_env("third-session"))

    assert result.returncode == 2
    assert "multiple open runs" in result.stderr
    assert _bound(project_root, "third-session") is None


def test_a_binding_to_a_closed_run_is_replaced_by_the_auto_bind(tmp_path):
    from _engine_test_helpers import mark_run_closed

    project_root = make_project(tmp_path)
    closed = _start_run(project_root, "stale-session")
    live = _start_run(project_root, "other-session")
    mark_run_closed(project_root, closed)

    result = run_ccpr(project_root, "status", env=_session_env("stale-session"))

    assert result.returncode == 0
    assert f"run: {live}" in result.stdout
    assert _bound(project_root, "stale-session") == live


def test_a_binding_to_a_missing_run_file_is_not_overwritten_by_the_auto_bind(tmp_path):
    """Bound to A on a branch, switched to a branch with exactly one open run B: the
    CLI may act on B but must not rebind the session, or a later gate/step would
    silently advance the wrong run once A is back.
    """
    project_root = make_project(tmp_path)
    hidden = _start_run(project_root, "branch-session")
    run_path = project_root / ".ccpr-state" / "runs" / f"{hidden}.md"
    content = run_path.read_bytes()
    run_path.unlink()
    other = _start_run(project_root, "other-session")

    status = run_ccpr(project_root, "status", env=_session_env("branch-session"))
    assert f"run: {other}" in status.stdout
    assert _bound(project_root, "branch-session") == hidden

    run_path.write_bytes(content)
    other_path = project_root / ".ccpr-state" / "runs" / f"{other}.md"
    other_path.unlink()  # back on the first branch only A is open

    status = run_ccpr(project_root, "status", env=_session_env("branch-session"))
    assert f"run: {hidden}" in status.stdout


def test_a_failing_auto_bind_is_a_warning_and_the_command_still_runs(tmp_path, monkeypatch, capsys):
    from ccpr.commands import context
    from ccpr.engine import session

    project_root = make_project(tmp_path)
    run_id = _start_run(project_root)

    def _boom(*args):
        raise OSError("disk full")

    monkeypatch.setattr(session, "bind", _boom)
    ctx = context.build_context(
        data_root=ccpr_data_dir(project_root), project=project_root, env={"CCPR_SESSION_ID": "s-1"}
    )

    assert context.resolve_run_id(ctx, None) == run_id
    assert _bound(project_root, "s-1") is None
    assert "warning: could not bind this session" in capsys.readouterr().err


def test_a_binding_to_a_missing_run_file_survives_a_branch_switch(tmp_path):
    project_root = make_project(tmp_path)
    hidden = _start_run(project_root, "branch-session")
    run_path = project_root / ".ccpr-state" / "runs" / f"{hidden}.md"
    content = run_path.read_bytes()
    run_path.unlink()  # a branch switch hides the run file

    assert run_ccpr(project_root, "status", env=_session_env("branch-session")).returncode == 3
    assert _bound(project_root, "branch-session") == hidden

    run_path.write_bytes(content)  # ... and brings it back

    status = run_ccpr(project_root, "status", "--json", env=_session_env("branch-session"))
    assert status.returncode == 0
    assert f'"run": "{hidden}"' in status.stdout


def test_resolve_run_names_how_the_run_was_selected(tmp_path):
    from ccpr.commands import context

    project_root = make_project(tmp_path)
    run_id = _start_run(project_root)
    bound_ctx = context.build_context(
        data_root=ccpr_data_dir(project_root), project=project_root, env={"CCPR_SESSION_ID": "s-1"}
    )
    no_session_ctx = context.build_context(data_root=ccpr_data_dir(project_root), project=project_root, env={})

    assert context.resolve_run(no_session_ctx, run_id) == (run_id, "flag")
    assert context.resolve_run(bound_ctx, None) == (run_id, "sole-open")  # binds the session as it selects
    assert context.resolve_run(bound_ctx, None) == (run_id, "session")


def _edit_run_file(project_root, run_id, old, new):
    import subprocess

    path = project_root / ".ccpr-state" / "runs" / f"{run_id}.md"
    path.write_text(path.read_text().replace(old, new, 1))
    subprocess.run(["git", "-C", str(project_root), "commit", "-q", "-m", "hand edit", "--", str(path)], check=True)


def _fail_gate_in_run_file(project_root, run_id, *, with_phase):
    extra = "\n  phase: triage\n  iteration: 0" if with_phase else ""
    last_gate = f"last_gate:\n  verdict: failed\n  attempt: 1\n  failed: []\n  at: '2026-01-01T00:00:00+00:00'{extra}"
    _edit_run_file(project_root, run_id, "gate_attempts: 0", "gate_attempts: 1")
    _edit_run_file(project_root, run_id, "last_gate: null", last_gate)


def test_status_json_reports_gate_attempts_and_how_the_run_was_selected(tmp_path):
    import json

    project_root = make_project(tmp_path)
    run_id = _start_run(project_root)
    _fail_gate_in_run_file(project_root, run_id, with_phase=True)

    payload = json.loads(run_ccpr(project_root, "status", "--json").stdout)

    assert payload["gate_attempts"] == 1
    assert payload["gate_attempts_left"] == 2
    assert payload["selected_by"] == "sole-open"
    assert payload["last_gate"]["phase"] == "triage"
    assert payload["last_gate"]["iteration"] == 0
    flagged = json.loads(run_ccpr(project_root, "status", "--json", "--run", run_id).stdout)
    assert flagged["selected_by"] == "flag"


def test_status_text_shows_attempts_left_the_last_gate_with_its_phase_and_the_selection(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start_run(project_root)
    _fail_gate_in_run_file(project_root, run_id, with_phase=True)

    out = run_ccpr(project_root, "status").stdout

    assert "gate attempts: 1 (2 left before a decision opens)" in out
    assert "last gate: failed in triage (iteration 0), attempt 1" in out
    assert "run selected by: sole-open" in out


def test_status_text_for_an_old_last_gate_without_a_phase_and_for_none(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start_run(project_root)
    assert "last gate: none" in run_ccpr(project_root, "status").stdout

    _fail_gate_in_run_file(project_root, run_id, with_phase=False)

    assert "last gate: failed, attempt 1" in run_ccpr(project_root, "status").stdout


def test_gate_attempts_left_never_goes_below_zero(tmp_path):
    import json

    project_root = make_project(tmp_path)
    run_id = _start_run(project_root)
    _edit_run_file(project_root, run_id, "gate_attempts: 0", "gate_attempts: 5")

    payload = json.loads(run_ccpr(project_root, "status", "--json").stdout)

    assert payload["gate_attempts_left"] == 0


def test_gate_attempts_left_is_null_once_the_gate_has_passed(tmp_path):
    import json

    project_root = make_project(tmp_path)
    run_id = _start_run(project_root)
    _edit_run_file(project_root, run_id, "gate_attempts: 0", "gate_attempts: 3")
    _edit_run_file(project_root, run_id, "gate_passed: false", "gate_passed: true")

    payload = json.loads(run_ccpr(project_root, "status", "--json").stdout)

    assert payload["gate_attempts"] == 3
    assert payload["gate_attempts_left"] is None
    assert "gate attempts: 3 (gate passed)" in run_ccpr(project_root, "status").stdout


def test_gate_attempts_left_is_null_for_a_closed_run(tmp_path):
    import json

    from test_cli_engine_closed_run import _closed_run

    project_root, run_id = _closed_run(tmp_path)

    payload = json.loads(run_ccpr(project_root, "status", "--run", run_id, "--json").stdout)
    text = run_ccpr(project_root, "status", "--run", run_id).stdout

    assert payload["gate_attempts_left"] is None
    assert f"gate attempts: {payload['gate_attempts']}\n" in text


def test_status_json_carries_neither_question_nor_choice_of_a_decided_decision(tmp_path):
    import json

    project_root = make_project(tmp_path)
    run_id = _start_run(project_root)
    decision = (
        "decisions:\n"
        "- id: decision-1\n"
        "  question: Which storage layout?\n"
        "  options:\n"
        "  - flat\n"
        "  - opt-zq-nested\n"
        "  state: decided\n"
        "  kind: repeat\n"
        "  choice: opt-zq-nested"
    )
    _edit_run_file(project_root, run_id, "decisions: []", decision)

    result = run_ccpr(project_root, "status", "--json")

    assert result.returncode == 0
    assert json.loads(result.stdout)["decisions_open"] == []
    assert "Which storage layout?" not in result.stdout
    assert "opt-zq-nested" not in result.stdout
