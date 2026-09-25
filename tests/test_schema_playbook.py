"""Tests for the playbook schema and its cross-field rules."""

from ccpr.schema.loader import load_dataclass
from ccpr.schema.playbook import PhaseEntry, Playbook, WorkItemPolicy

VALID = {
    "id": "bugfix",
    "version": 1,
    "title": "Bugfix",
    "summary": "Fix a reported bug end to end.",
    "work_item": {"mode": "required", "types": ["bug"]},
    "phases": [
        {"use": "p5-implementation"},
        {
            "use": "p6-quality",
            "team": [],
            "outcomes": {"pass": "continue", "fail": "end:regression"},
        },
    ],
}


def test_valid_playbook_loads_without_issues():
    instance, issues = load_dataclass(VALID, Playbook)

    assert issues == []
    assert instance.id == "bugfix"
    assert instance.phases[1].team == []


def test_phase_entry_mcp_tools_defaults_to_none():
    instance, issues = load_dataclass(VALID, Playbook)

    assert issues == []
    assert instance.phases[0].mcp_tools is None


def test_phase_entry_mcp_tools_can_override_the_manifest():
    data = {
        **VALID,
        "phases": [
            {"use": "p5-implementation", "mcp_tools": ["mcp__github__*"]},
        ],
    }

    instance, issues = load_dataclass(data, Playbook)

    assert issues == []
    assert instance.phases[0].mcp_tools == ["mcp__github__*"]


def test_id_must_be_kebab_case():
    data = {**VALID, "id": "Not_Kebab"}

    instance, issues = load_dataclass(data, Playbook)

    assert instance is None
    assert any("id" in i.reason.lower() for i in issues)


def test_id_regex_rejects_trailing_newline():
    data = {**VALID, "id": "bugfix\n"}

    instance, issues = load_dataclass(data, Playbook)

    assert instance is None
    assert any("id" in i.reason.lower() for i in issues)


def test_version_must_be_at_least_one():
    data = {**VALID, "version": 0}

    instance, issues = load_dataclass(data, Playbook)

    assert instance is None
    assert any("version" in i.reason.lower() for i in issues)


def test_phases_must_not_be_empty():
    data = {**VALID, "phases": []}

    instance, issues = load_dataclass(data, Playbook)

    assert instance is None
    assert any("phases" in i.reason.lower() for i in issues)


def test_based_on_must_look_like_id_at_version():
    data = {**VALID, "based_on": "not-valid"}

    instance, issues = load_dataclass(data, Playbook)

    assert instance is None
    assert any("based_on" in i.reason.lower() for i in issues)


def test_based_on_valid_format_passes():
    data = {**VALID, "based_on": "bugfix@1"}

    instance, issues = load_dataclass(data, Playbook)

    assert issues == []
    assert instance.based_on == "bugfix@1"


def test_outcome_target_must_be_continue_end_or_handoff():
    data = {
        **VALID,
        "phases": [{"use": "p5-implementation", "outcomes": {"weird": "??"}}],
    }

    instance, issues = load_dataclass(data, Playbook)

    assert instance is None
    assert any("outcomes" in i.reason for i in issues)


def test_outcome_target_handoff_with_valid_playbook_id_passes():
    data = {
        **VALID,
        "phases": [{"use": "p5-implementation", "outcomes": {"escalate": "handoff:security-review"}}],
    }

    instance, issues = load_dataclass(data, Playbook)

    assert issues == []


def test_phase_entry_repeat_accepts_per_sprint():
    entry, issues = load_dataclass({"use": "p5-implementation", "repeat": "per-sprint"}, PhaseEntry)

    assert issues == []
    assert entry.repeat == "per-sprint"


def test_work_item_mode_rejects_unknown_value():
    data = {**VALID, "work_item": {"mode": "sometimes"}}

    instance, issues = load_dataclass(data, Playbook)

    assert instance is None
    assert any(i.field_path == "work_item.mode" for i in issues)


def test_work_item_types_rejects_a_value_outside_the_work_item_type_enum():
    data = {**VALID, "work_item": {"mode": "required", "types": ["fix"]}}

    instance, issues = load_dataclass(data, Playbook)

    assert instance is None
    assert any("work_item.types" in i.field_path for i in issues)


def test_milestone_defaults_to_mode_none_when_omitted():
    instance, issues = load_dataclass(VALID, Playbook)

    assert issues == []
    assert instance.milestone.mode == "none"


def test_milestone_mode_accepts_required():
    data = {**VALID, "milestone": {"mode": "required"}}

    instance, issues = load_dataclass(data, Playbook)

    assert issues == []
    assert instance.milestone.mode == "required"


def test_milestone_mode_rejects_unknown_value():
    data = {**VALID, "milestone": {"mode": "sometimes"}}

    instance, issues = load_dataclass(data, Playbook)

    assert instance is None
    assert any(i.field_path == "milestone.mode" for i in issues)
