"""`ccpr gate --judge` must never silently drop a judgement: a partial or
misdirected `--judge` is an error and records nothing.

Uses the real `project-setup` recipe, whose definition of done has four
pending manual criteria (dod[1] to dod[4]) and two machine-checked ones (dod[0] and
dod[5], the constitution file).
"""

import json

from _cli_engine_test_helpers import DEFAULT_CONFIG, SHIPPED_DATA_ROOT, make_project, run_ccpr, run_step_done


def _project_at_dod_gate(tmp_path):
    project_root = make_project(tmp_path, config=DEFAULT_CONFIG, source_root=SHIPPED_DATA_ROOT)
    run_ccpr(project_root, "runs", "start", "project-setup")
    for step_id in (
        "detect",
        "ask",
        "write",
        "check",
        "specialize/ask",
        "specialize/facts",
        "specialize/apply",
        "constitution",
        "commit",
    ):
        run_step_done(project_root, step_id)
    constitution = project_root / ".claude" / "rules" / "constitution.md"
    constitution.parent.mkdir(parents=True, exist_ok=True)
    constitution.write_text("## Must\n\n## Should\n", encoding="utf-8")
    assert run_ccpr(project_root, "gate").returncode == 0  # phase gate, passes trivially
    return project_root


def _statuses(project_root):
    result = run_ccpr(project_root, "gate", "--non-interactive", "--json")
    assert result.returncode == 0, result.stderr
    return {c["id"]: c["status"] for c in json.loads(result.stdout)["criteria"]}


def test_gate_partial_judge_is_an_error_and_records_nothing(tmp_path):
    project_root = _project_at_dod_gate(tmp_path)

    result = run_ccpr(project_root, "gate-manual", "--judge", "dod[1]=pass:ok", "--non-interactive", "--json")

    assert result.returncode != 0
    assert "dod[2]" in result.stderr
    assert "--judge" in result.stderr
    statuses = _statuses(project_root)
    assert statuses["dod[1]"] == "pending"
    assert statuses["dod[2]"] == "pending"


def test_gate_judging_all_pending_criteria_records_the_verdict(tmp_path):
    project_root = _project_at_dod_gate(tmp_path)

    result = run_ccpr(
        project_root,
        "gate-manual",
        "--judge",
        "dod[1]=pass",
        "--judge",
        "dod[2]=pass",
        "--judge",
        "dod[3]=pass",
        "--judge",
        "dod[4]=pass",
        "--non-interactive",
        "--json",
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["verdict"] == "passed"


def test_gate_without_judge_stays_a_status_query(tmp_path):
    project_root = _project_at_dod_gate(tmp_path)

    result = run_ccpr(project_root, "gate", "--non-interactive", "--json")

    assert result.returncode == 0
    assert json.loads(result.stdout)["verdict"] is None


def test_gate_judge_for_an_unknown_criterion_is_an_error(tmp_path):
    project_root = _project_at_dod_gate(tmp_path)

    result = run_ccpr(
        project_root,
        "gate-manual",
        "--judge",
        "dod[1]=pass",
        "--judge",
        "dod[2]=pass",
        "--judge",
        "dod[3]=pass",
        "--judge",
        "dod[4]=pass",
        "--judge",
        "nope[9]=pass",
        "--non-interactive",
    )

    assert result.returncode != 0
    assert "nope[9]" in result.stderr
    assert _statuses(project_root)["dod[1]"] == "pending"


def test_gate_judge_for_a_criterion_that_is_not_pending_is_an_error(tmp_path):
    project_root = _project_at_dod_gate(tmp_path)

    result = run_ccpr(
        project_root,
        "gate-manual",
        "--judge",
        "dod[0]=fail",
        "--judge",
        "dod[1]=pass",
        "--judge",
        "dod[2]=pass",
        "--judge",
        "dod[3]=pass",
        "--judge",
        "dod[4]=pass",
        "--non-interactive",
    )

    assert result.returncode != 0
    assert "dod[0]" in result.stderr
    assert _statuses(project_root)["dod[1]"] == "pending"


def test_gate_partial_judge_lists_the_still_pending_criteria_in_criteria_order(tmp_path):
    project_root = _project_at_dod_gate(tmp_path)

    result = run_ccpr(project_root, "gate-manual", "--judge", "dod[3]=pass:ok", "--non-interactive")

    assert result.returncode != 0
    assert "still pending: dod[1], dod[2], dod[4]." in result.stderr
