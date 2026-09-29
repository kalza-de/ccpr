"""Tests for `ccpr decide` -- resolving an open Decision, routed to
either `ccpr.engine.flow.decide()` (a repeat decision) or
`ccpr.engine.gate.decide_gate()` (a decision opened after three
consecutive gate failures), by the decision id's `gate-phase-`/
`gate-dod-` prefix.
"""

import json

from _cli_engine_test_helpers import make_project, run_ccpr


def _fail_triage_gate_three_times(project_root):
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "bug")
    for _ in range(3):
        run_ccpr(project_root, "gate", "--judge", "exit[0]=fail:not ready")


def test_gate_fails_three_times_opens_a_decision(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    status = run_ccpr(project_root, "status", "--json")
    payload = json.loads(status.stdout)
    assert payload["decisions_open"] == ["gate-phase-triage-attempt-3"]
    # A gate-failure decision is ccpr.engine.gate's own bookkeeping, not
    # ccpr.engine.flow's -- next_action() still reports GateDue (the
    # phase's own steps/outcome are unaffected); attempting to
    # evaluate/judge the gate again is what actually enforces the
    # decision (see test_gate_while_a_gate_decision_is_open_is_rejected).
    assert payload["next_action"]["type"] == "gate_due"


def test_gate_while_a_gate_decision_is_open_is_rejected(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    result = run_ccpr(project_root, "gate", "--judge", "exit[0]=pass")

    assert result.returncode == 1


def test_decide_pass_with_conditions_requires_a_defer_or_item(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    result = run_ccpr(
        project_root, "decide", "gate-phase-triage-attempt-3", "pass-with-conditions"
    )

    assert result.returncode == 2


def test_decide_rejects_defer_on_an_option_other_than_pass_with_conditions(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    result = run_ccpr(
        project_root, "decide", "gate-phase-triage-attempt-3", "retry", "--defer", "follow-up work"
    )

    assert result.returncode == 2
    assert "--defer" in result.stderr


def test_decide_pass_with_conditions_advances_and_records_the_deferred_item(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    result = run_ccpr(
        project_root,
        "decide",
        "gate-phase-triage-attempt-3",
        "pass-with-conditions",
        "--defer",
        "add a regression test",
        "--json",
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["closed"] is False
    assert payload["phase"] == "fix"

    status = run_ccpr(project_root, "status", "--json")
    status_payload = json.loads(status.stdout)
    assert status_payload["phase"] == "fix"
    assert len(status_payload["deferred_items"]) == 1

    item = run_ccpr(project_root, "item", "show", status_payload["deferred_items"][0], "--json")
    assert json.loads(item.stdout)["fields"]["title"] == "add a regression test"


def test_decide_retry_clears_the_decision_and_resets_attempts(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    result = run_ccpr(project_root, "decide", "gate-phase-triage-attempt-3", "retry", "--json")

    assert result.returncode == 0
    status = run_ccpr(project_root, "status", "--json")
    payload = json.loads(status.stdout)
    assert payload["decisions_open"] == []
    assert payload["phase"] == "triage"

    # Now judgeable again since the decision was cleared.
    passed = run_ccpr(project_root, "gate", "--judge", "exit[0]=pass")
    assert passed.returncode == 0


def test_decide_abort_closes_the_run(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    result = run_ccpr(project_root, "decide", "gate-phase-triage-attempt-3", "abort", "--json")

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["closed"] is True

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []


def test_decide_unknown_decision_id_is_an_engine_error(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "decide", "no-such-decision", "whatever")

    assert result.returncode == 1
    # gate.decide_gate() looks up the decision via `next((...), None)`
    # and raises the intended GateError for a `None` result -- without
    # that default, a bare StopIteration would also exit 1 here, so the
    # returncode alone can't tell "clean engine error" apart from
    # "crashed with a traceback".
    assert "Traceback" not in result.stderr


def test_decide_gate_decision_with_an_unknown_run_id_is_a_clean_engine_error(tmp_path):
    # gate.decide_gate() starts with runs.load_run(), which raises
    # RunNotFoundError for a bad id -- the gate-decision routing branch
    # must catch it too (a sibling bug to the flow.decide() branch,
    # which already did), never leak an uncaught traceback.
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(
        project_root, "decide", "gate-phase-triage-attempt-3", "retry", "--run", "does-not-exist"
    )

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert "does-not-exist" in result.stderr


def test_decide_correctly_routes_a_phase_named_like_the_gate_decision_prefix(tmp_path):
    # A repeat-decision id for a phase literally named "gate-phase" or
    # "gate-dod" (e.g. "gate-phase-iteration-0-repeat") must not be
    # misrouted to gate.decide_gate() just because it starts with
    # "gate-phase-" -- only the full gate-decision shape
    # ("gate-<phase|dod>-...-attempt-<n>") should route there.
    from ccpr.commands.decide_cmd import _is_gate_decision

    assert _is_gate_decision("gate-phase-triage-attempt-3") is True
    assert _is_gate_decision("gate-dod-postmortem-attempt-1") is True
    assert _is_gate_decision("gate-phase-iteration-0-repeat") is False
    assert _is_gate_decision("triage-iteration-0-repeat") is False


def test_status_in_the_bound_session_after_abort_says_no_open_run(tmp_path):
    import os

    project_root = make_project(tmp_path)
    env = dict(os.environ, CCPR_SESSION_ID="abort-session")
    run_ccpr(project_root, "runs", "start", "bugfix", env=env)
    run_ccpr(project_root, "step", "done", "investigate", env=env)
    run_ccpr(project_root, "outcome", "bug", env=env)
    for _ in range(3):
        run_ccpr(project_root, "gate", "--judge", "exit[0]=fail:not ready", env=env)
    run_ccpr(project_root, "decide", "gate-phase-triage-attempt-3", "abort", env=env)

    status = run_ccpr(project_root, "status", env=env)

    assert status.returncode == 3
    assert "no open run" in status.stderr + status.stdout
