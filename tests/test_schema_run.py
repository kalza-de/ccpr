"""Tests for the per-run state file schema."""

from ccpr.schema.loader import load_dataclass
from ccpr.schema.run import CommandPass, EntryDeclaration, LastGate, ReadOnlyBaseline, RunState

VALID = {
    "run": "run-2026-01",
    "status": "open",
    "recipe": "bugfix",
    "recipe_version": 1,
    "phase": "p5-implementation",
    "iteration": 0,
    "gate_attempts": 0,
    "ccpr_ref": "v1.0.0",
    "decisions": [],
}


def test_valid_run_state_loads_without_issues():
    instance, issues = load_dataclass(VALID, RunState)

    assert issues == []
    assert instance.status == "open"


def test_milestone_defaults_to_none_when_omitted():
    instance, issues = load_dataclass(VALID, RunState)

    assert issues == []
    assert instance.milestone is None


def test_milestone_accepts_a_given_name():
    data = {**VALID, "milestone": "sprint-1"}

    instance, issues = load_dataclass(data, RunState)

    assert issues == []
    assert instance.milestone == "sprint-1"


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
                "kind": "repeat",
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
                "kind": "repeat",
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
                "kind": "repeat",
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
                "kind": "repeat",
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
        "decisions": [{"id": "d1", "question": "Continue?", "options": ["yes"], "kind": "repeat", "state": "open"}],
    }

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    assert any("options" in i.reason.lower() for i in issues)


def test_conditions_field_is_rejected_as_removed():
    """A run file predating IC-17/IC-52 can still carry the old
    text/due `conditions` list -- there is no migration shim (pre-1.0):
    it must fail loudly, not be silently ignored or half-loaded.
    """
    data = {
        **VALID,
        "conditions": [{"text": "PO sign-off", "due": "p7-launch", "status": "open"}],
    }

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    assert any(i.field_path == "conditions" and "removed" in i.reason for i in issues)


def test_deferred_items_defaults_to_an_empty_list():
    instance, issues = load_dataclass(VALID, RunState)

    assert issues == []
    assert instance.deferred_items == []


def test_deferred_items_round_trips():
    data = {**VALID, "deferred_items": ["wi-a1b2c3", "wi-d4e5f6"]}

    instance, issues = load_dataclass(data, RunState)

    assert issues == []
    assert instance.deferred_items == ["wi-a1b2c3", "wi-d4e5f6"]


def test_steps_done_outcome_and_gate_passed_default_to_untouched():
    instance, issues = load_dataclass(VALID, RunState)

    assert issues == []
    assert instance.steps_done == []
    assert instance.outcome is None
    assert instance.gate_passed is False
    assert instance.entry is None


def test_steps_done_accepts_a_list_of_step_ids():
    data = {**VALID, "steps_done": ["implement", "review-a"]}

    instance, issues = load_dataclass(data, RunState)

    assert issues == []
    assert instance.steps_done == ["implement", "review-a"]


def test_entry_declaration_round_trips():
    data = {
        **VALID,
        "entry": {
            "phase": "p3-architecture",
            "reason": "work item was already past triage/fix when the run started",
            "declared_done": ["p0-problem", "p1-conception", "p2-validation"],
            "iteration": 0,
        },
    }

    instance, issues = load_dataclass(data, RunState)

    assert issues == []
    assert instance.entry == EntryDeclaration(
        phase="p3-architecture",
        reason="work item was already past triage/fix when the run started",
        declared_done=["p0-problem", "p1-conception", "p2-validation"],
        iteration=0,
    )


def test_entry_declaration_rejects_an_empty_reason():
    data = {
        **VALID,
        "entry": {"phase": "p3-architecture", "reason": "  ", "declared_done": []},
    }

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    assert any("reason" in i.reason.lower() for i in issues)


def test_entry_declaration_rejects_a_negative_iteration():
    data = {
        **VALID,
        "entry": {"phase": "sprint", "reason": "resuming after an outage", "declared_done": [], "iteration": -1},
    }

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    assert any("iteration" in i.reason for i in issues)


def test_last_gate_defaults_to_none():
    instance, issues = load_dataclass(VALID, RunState)

    assert issues == []
    assert instance.last_gate is None


def test_last_gate_round_trips():
    data = {
        **VALID,
        "last_gate": {
            "verdict": "failed",
            "attempt": 2,
            "failed": ["exit[0]", "exit[1]"],
            "at": "2026-01-01T00:00:00+00:00",
        },
    }

    instance, issues = load_dataclass(data, RunState)

    assert issues == []
    assert instance.last_gate == LastGate(
        verdict="failed", attempt=2, failed=["exit[0]", "exit[1]"], at="2026-01-01T00:00:00+00:00"
    )


def test_last_gate_phase_and_iteration_are_optional_and_round_trip():
    old = {"verdict": "failed", "attempt": 1, "failed": [], "at": "2026-01-01T00:00:00+00:00"}
    loaded_old, issues = load_dataclass({**VALID, "last_gate": old}, RunState)
    assert issues == []
    assert loaded_old.last_gate.phase is None
    assert loaded_old.last_gate.iteration is None

    loaded, issues = load_dataclass({**VALID, "last_gate": {**old, "phase": "p2", "iteration": 3}}, RunState)
    assert issues == []
    assert (loaded.last_gate.phase, loaded.last_gate.iteration) == ("p2", 3)


def test_last_gate_verdict_rejects_unknown_value():
    data = {
        **VALID,
        "last_gate": {"verdict": "bogus", "attempt": 1, "failed": [], "at": "2026-01-01T00:00:00+00:00"},
    }

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    assert any("verdict" in i.field_path for i in issues)


def test_read_only_baseline_defaults_to_none():
    instance, issues = load_dataclass(VALID, RunState)

    assert issues == []
    assert instance.read_only_baseline is None


def test_read_only_baseline_round_trips():
    data = {
        **VALID,
        "read_only_baseline": {"phase": "p5-implementation", "tree": "deadbeef"},
    }

    instance, issues = load_dataclass(data, RunState)

    assert issues == []
    assert instance.read_only_baseline == ReadOnlyBaseline(phase="p5-implementation", tree="deadbeef")


def test_read_only_baseline_rejects_the_pre_ic_75_head_and_status_hash_shape():
    """A run file predating IC-75 can still carry the old `head`/
    `status_hash` baseline shape -- there is no migration shim
    (pre-1.0): it must fail loudly with a message pointing at the
    replacement field, not be silently ignored or half-loaded as a
    baseline missing its now-required `tree`.
    """
    data = {
        **VALID,
        "read_only_baseline": {"phase": "p5-implementation", "head": "deadbeef", "status_hash": "abc123"},
    }

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    issue_paths = {i.field_path: i.reason for i in issues}
    assert "removed" in issue_paths["read_only_baseline.head"]
    assert "removed" in issue_paths["read_only_baseline.status_hash"]
    assert any(i.field_path == "read_only_baseline.tree" and "missing" in i.reason for i in issues)


def test_iteration_base_defaults_to_none():
    instance, issues = load_dataclass(VALID, RunState)

    assert issues == []
    assert instance.iteration_base is None


def test_iteration_base_round_trips():
    data = {**VALID, "iteration_base": "deadbeef1234"}

    instance, issues = load_dataclass(data, RunState)

    assert issues == []
    assert instance.iteration_base == "deadbeef1234"


def test_run_base_defaults_to_none():
    instance, issues = load_dataclass(VALID, RunState)

    assert issues == []
    assert instance.run_base is None


def test_run_base_round_trips():
    data = {**VALID, "run_base": "cafef00d5678"}

    instance, issues = load_dataclass(data, RunState)

    assert issues == []
    assert instance.run_base == "cafef00d5678"


def test_content_bases_default_to_none_for_run_files_written_before_them():
    instance, issues = load_dataclass(VALID, RunState)

    assert issues == []
    assert instance.iteration_content_base is None
    assert instance.run_content_base is None


def test_content_bases_round_trip():
    data = {**VALID, "iteration_content_base": "a" * 40, "run_content_base": "b" * 40}

    instance, issues = load_dataclass(data, RunState)

    assert issues == []
    assert instance.iteration_content_base == "a" * 40
    assert instance.run_content_base == "b" * 40


def test_worktree_content_bases_default_to_none_and_round_trip():
    default, issues = load_dataclass(VALID, RunState)
    assert issues == []
    assert default.worktree_iteration_content_base is None
    assert default.worktree_run_content_base is None

    data = {**VALID, "worktree_iteration_content_base": "a" * 40, "worktree_run_content_base": "b" * 40}
    instance, issues = load_dataclass(data, RunState)

    assert issues == []
    assert instance.worktree_iteration_content_base == "a" * 40
    assert instance.worktree_run_content_base == "b" * 40


def test_work_item_defaults_to_none():
    instance, issues = load_dataclass(VALID, RunState)

    assert issues == []
    assert instance.work_item is None


def test_work_item_round_trips():
    data = {**VALID, "work_item": "IC-51"}

    instance, issues = load_dataclass(data, RunState)

    assert issues == []
    assert instance.work_item == "IC-51"


def test_playbook_fields_are_rejected_as_renamed_to_recipe():
    """A run file written before the playbook -> recipe rename must fail
    loudly (pre-1.0: no alias), naming the new field, not be ignored.
    """
    data = {k: v for k, v in VALID.items() if k not in ("recipe", "recipe_version")}
    data["playbook"] = "bugfix"
    data["playbook_version"] = 1

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    reasons = {i.field_path: i.reason for i in issues}
    assert "renamed to 'recipe'" in reasons["playbook"]
    assert "renamed to 'recipe_version'" in reasons["playbook_version"]


def test_sprint_defaults_to_none_and_accepts_a_given_name():
    default, default_issues = load_dataclass(VALID, RunState)
    given, given_issues = load_dataclass({**VALID, "sprint": "APP Sprint 2"}, RunState)

    assert default_issues == [] and given_issues == []
    assert default.sprint is None
    assert given.sprint == "APP Sprint 2"


def _decision(decision_id, **overrides):
    return {
        "id": decision_id,
        "question": "Continue?",
        "options": ["yes", "no"],
        "state": "open",
        "kind": "phase-gate",
        **overrides,
    }


def test_decision_ids_must_be_unique_within_a_run():
    data = {**VALID, "decisions": [_decision("d1", state="decided", choice="yes"), _decision("d1")]}

    instance, issues = load_dataclass(data, RunState)

    assert instance is None
    assert any("d1" in i.reason and "unique" in i.reason for i in issues)


def test_decision_requires_a_kind():
    decision = _decision("d1")
    del decision["kind"]

    instance, issues = load_dataclass({**VALID, "decisions": [decision]}, RunState)

    assert instance is None
    assert any("kind" in i.field_path for i in issues)


def test_decision_kind_only_accepts_known_values():
    for kind in ("other", "gate", "phase", "repeat-gate"):
        instance, _issues = load_dataclass({**VALID, "decisions": [_decision("d1", kind=kind)]}, RunState)

        assert instance is None, kind


def test_step_field_is_rejected_as_removed():
    instance, issues = load_dataclass({**VALID, "step": "write-tests"}, RunState)

    assert instance is None
    assert any(i.field_path == "step" and "removed" in i.reason for i in issues)


def _without_ccpr_ref(data):
    return {key: value for key, value in data.items() if key != "ccpr_ref"}


def test_a_run_file_with_only_the_legacy_ccpr_ref_loads():
    instance, issues = load_dataclass({**VALID, "status": "closed"}, RunState)

    assert issues == []
    assert instance.ccpr_ref == "v1.0.0"
    assert instance.ccpr_version is None


def test_a_run_file_with_only_ccpr_version_loads():
    instance, issues = load_dataclass({**_without_ccpr_ref(VALID), "ccpr_version": "0.4.0"}, RunState)

    assert issues == []
    assert instance.ccpr_version == "0.4.0"
    assert instance.ccpr_ref is None


def test_a_run_file_with_neither_ccpr_version_nor_ccpr_ref_is_rejected():
    instance, issues = load_dataclass(_without_ccpr_ref(VALID), RunState)

    assert instance is None
    assert any("ccpr_version" in i.reason and "ccpr_ref" in i.reason for i in issues)


def test_an_unparseable_ccpr_version_is_rejected_naming_the_value():
    instance, issues = load_dataclass({**VALID, "ccpr_version": "banane"}, RunState)

    assert instance is None
    assert any("ccpr_version" in i.reason and "'banane'" in i.reason for i in issues)


def test_sprint_base_defaults_to_none_so_an_older_run_file_loads_unchanged():
    older, older_issues = load_dataclass({**VALID, "sprint": "APP Sprint 2"}, RunState)
    given, given_issues = load_dataclass({**VALID, "sprint": "APP Sprint 2", "sprint_base": "main"}, RunState)

    assert older_issues == [] and given_issues == []
    assert older.sprint_base is None
    assert given.sprint_base == "main"


def test_worktree_defaults_to_false_for_a_run_file_without_it_and_round_trips():
    without, issues_without = load_dataclass(VALID, RunState)
    with_field, issues_with = load_dataclass({**VALID, "worktree": True}, RunState)

    assert issues_without == [] and issues_with == []
    assert without.worktree is False
    assert with_field.worktree is True


def test_worktree_rejects_a_non_boolean():
    instance, issues = load_dataclass({**VALID, "worktree": "yes"}, RunState)

    assert instance is None
    assert any(i.field_path == "worktree" for i in issues), issues


def test_command_passes_default_to_empty():
    instance, issues = load_dataclass(VALID, RunState)

    assert issues == []
    assert instance.command_passes == {}


def test_command_passes_round_trips():
    recorded = {"command": "pytest -q", "tree": "a" * 40, "commit": "b" * 40, "phase": "change-build", "attempt": 2}
    data = {**VALID, "command_passes": {"tests": recorded}}

    instance, issues = load_dataclass(data, RunState)

    assert issues == []
    assert instance.command_passes == {"tests": CommandPass(**recorded)}
