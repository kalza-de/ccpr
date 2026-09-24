"""Tests for `ccpr gate` (evaluate/record-verdict on the current phase's
exit criteria or the playbook's definition of done).
"""

import json

from _cli_engine_test_helpers import make_project, run_ccpr


def _start_and_reach_triage_gate(project_root):
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "bug")


def test_gate_while_steps_are_open_is_rejected(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "gate")

    assert result.returncode == 1


def test_gate_bare_reports_a_pending_manual_criterion(tmp_path):
    project_root = make_project(tmp_path)
    _start_and_reach_triage_gate(project_root)

    result = run_ccpr(project_root, "gate", "--json")

    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert report["verdict"] is None
    assert report["scope"] == "phase"
    assert report["phase"] == "triage"
    [criterion] = report["criteria"]
    assert criterion["status"] == "pending"
    assert criterion["type"] == "manual"


def test_gate_judge_pass_records_the_verdict_and_advances_the_phase(tmp_path):
    project_root = make_project(tmp_path)
    _start_and_reach_triage_gate(project_root)

    result = run_ccpr(project_root, "gate", "--judge", "exit[0]=pass", "--json")

    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert report["verdict"] == "passed"

    status = run_ccpr(project_root, "status", "--json")
    assert json.loads(status.stdout)["phase"] == "fix"


def test_gate_judge_fail_records_the_verdict_and_stays_on_the_phase(tmp_path):
    project_root = make_project(tmp_path)
    _start_and_reach_triage_gate(project_root)

    result = run_ccpr(project_root, "gate", "--judge", "exit[0]=fail:not ready yet", "--json")

    assert result.returncode == 1
    report = json.loads(result.stdout)
    assert report["verdict"] == "failed"

    status = run_ccpr(project_root, "status", "--json")
    assert json.loads(status.stdout)["phase"] == "triage"


def test_gate_judge_with_malformed_syntax_is_a_usage_error(tmp_path):
    project_root = make_project(tmp_path)
    _start_and_reach_triage_gate(project_root)

    result = run_ccpr(project_root, "gate", "--judge", "exit[0]-pass")

    assert result.returncode == 2


def test_gate_with_an_unknown_run_id_is_a_clean_engine_error(tmp_path):
    # ccpr.engine.gate._scope() starts with runs.load_run(), which
    # raises RunNotFoundError for a bad id -- must surface as a clean
    # exit 1 + message, never an uncaught traceback.
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "gate", "--run", "does-not-exist")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert "does-not-exist" in result.stderr


def test_gate_judge_pass_on_an_end_outcome_closes_the_run_and_reports_it(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "not_reproducible")

    result = run_ccpr(project_root, "gate", "--judge", "exit[0]=pass", "--json")

    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert report["verdict"] == "passed"
    assert report["closed"] is True
    assert report["result"] == "rejected"
    assert report["handoff"] is None

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []


def test_gate_judge_pass_on_an_end_outcome_prints_the_closed_result_as_text(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "not_reproducible")

    result = run_ccpr(project_root, "gate", "--judge", "exit[0]=pass")

    assert result.returncode == 0
    assert "closed" in result.stdout
    assert "rejected" in result.stdout


def test_gate_judge_pass_with_a_continuing_outcome_reports_not_closed(tmp_path):
    project_root = make_project(tmp_path)
    _start_and_reach_triage_gate(project_root)

    result = run_ccpr(project_root, "gate", "--judge", "exit[0]=pass", "--json")

    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert report["closed"] is False
    assert report["result"] is None
    assert report["handoff"] is None


def test_gate_judge_repeatable_flag_covers_multiple_criteria(tmp_path):
    project_root = make_project(tmp_path)
    _start_and_reach_triage_gate(project_root)
    run_ccpr(project_root, "gate", "--judge", "exit[0]=pass")  # -> fix
    run_ccpr(project_root, "step", "done", "implement")
    run_ccpr(project_root, "gate", "--judge", "exit[0]=pass")  # -> review
    run_ccpr(project_root, "step", "done", "code-review")

    result = run_ccpr(project_root, "gate", "--judge", "exit[0]=pass", "--json")

    assert result.returncode == 0
    status = run_ccpr(project_root, "status", "--json")
    assert json.loads(status.stdout)["phase"] == "postmortem"
