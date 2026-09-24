"""Tests for the per-run state file schema."""

from ccpr.schema.loader import load_dataclass
from ccpr.schema.run import Condition, Decision, RunState

VALID = {
    "run": "run-2026-01",
    "status": "open",
    "playbook": "bugfix",
    "playbook_version": 1,
    "phase": "p5-implementation",
    "iteration": 0,
    "gate_attempts": 0,
    "ccpr_ref": "v1.0.0",
    "decisions": [],
    "conditions": [],
}


def test_valid_run_state_loads_without_issues():
    instance, issues = load_dataclass(VALID, RunState)

    assert issues == []
    assert instance.status == "open"


def test_status_rejects_unknown_value():
    data = {**VALID, "status": "paused"}

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    assert any(i.field_path == "status" for i in issues)


def test_iteration_must_be_non_negative():
    data = {**VALID, "iteration": -1}

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    assert any("iteration" in i.reason for i in issues)


def test_gate_attempts_must_be_non_negative():
    data = {**VALID, "gate_attempts": -1}

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    assert any("gate_attempts" in i.reason for i in issues)


def test_decided_decision_without_choice_is_rejected():
    data = {
        **VALID,
        "decisions": [
            {
                "id": "d1",
                "question": "Lean or Full?",
                "options": ["lean", "full"],
                "state": "decided",
            }
        ],
    }

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    assert any("choice" in i.reason.lower() for i in issues)


def test_decided_decision_with_choice_not_in_options_is_rejected():
    data = {
        **VALID,
        "decisions": [
            {
                "id": "d1",
                "question": "Lean or Full?",
                "options": ["lean", "full"],
                "state": "decided",
                "choice": "medium",
            }
        ],
    }

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    assert any("choice" in i.reason.lower() for i in issues)


def test_decided_decision_with_valid_choice_passes():
    data = {
        **VALID,
        "decisions": [
            {
                "id": "d1",
                "question": "Lean or Full?",
                "options": ["lean", "full"],
                "state": "decided",
                "choice": "full",
            }
        ],
    }

    instance, issues = load_dataclass(data, RunState)

    assert issues == []


def test_open_decision_with_choice_set_is_rejected():
    data = {
        **VALID,
        "decisions": [
            {
                "id": "d1",
                "question": "Lean or Full?",
                "options": ["lean", "full"],
                "state": "open",
                "choice": "full",
            }
        ],
    }

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    assert any("choice" in i.reason.lower() for i in issues)


def test_decision_requires_at_least_two_options():
    data = {
        **VALID,
        "decisions": [{"id": "d1", "question": "Continue?", "options": ["yes"], "state": "open"}],
    }

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    assert any("options" in i.reason.lower() for i in issues)


def test_condition_status_rejects_unknown_value():
    data = {
        **VALID,
        "conditions": [{"text": "PO sign-off", "due": "p7-launch", "status": "pending"}],
    }

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    assert any(i.field_path == "conditions[0].status" for i in issues)
