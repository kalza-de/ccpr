"""Tests for the phase manifest and step file schemas."""

from ccpr.schema.loader import load_dataclass
from ccpr.schema.phase import ParallelStep, PhaseManifest
from ccpr.schema.step import Step

VALID_MANIFEST = {
    "id": "p5-implementation",
    "title": "Implementation",
    "tags": ["build"],
    "team": ["senior-developer", "code-reviewer"],
    "gate_by": "qa-tester",
    "inputs": ["docs/BACKLOG.md"],
    "outputs": ["docs/HANDOVER.md"],
    "steps": ["implement", {"parallel": ["review", "test"]}],
    "exit": [{"type": "command", "run": "tests"}],
}


def test_valid_manifest_loads_without_issues():
    instance, issues = load_dataclass(VALID_MANIFEST, PhaseManifest)

    assert issues == []
    assert instance.steps[0] == "implement"
    assert instance.steps[1] == ParallelStep(parallel=["review", "test"])


def test_may_change_defaults_to_empty():
    instance, issues = load_dataclass(VALID_MANIFEST, PhaseManifest)

    assert issues == []
    assert instance.may_change == []


def test_may_change_loads_a_list_of_paths():
    data = {**VALID_MANIFEST, "may_change": ["ccpr.config.yml", "docs/**"]}

    instance, issues = load_dataclass(data, PhaseManifest)

    assert issues == []
    assert instance.may_change == ["ccpr.config.yml", "docs/**"]


def test_may_change_rejects_a_path_outside_the_project():
    data = {**VALID_MANIFEST, "may_change": ["../elsewhere"]}

    instance, issues = load_dataclass(data, PhaseManifest)

    assert instance is None
    assert any("may_change" in i.reason for i in issues)


def test_may_change_on_a_read_only_phase_is_rejected():
    data = {**VALID_MANIFEST, "read_only": True, "may_change": ["docs/**"]}

    instance, issues = load_dataclass(data, PhaseManifest)

    assert instance is None
    assert any("may_change" in i.reason and "read_only" in i.reason for i in issues)


def test_a_read_only_phase_without_may_change_is_valid():
    data = {**VALID_MANIFEST, "read_only": True}

    instance, issues = load_dataclass(data, PhaseManifest)

    assert issues == []


def test_gate_by_must_not_be_in_team():
    data = {**VALID_MANIFEST, "gate_by": "senior-developer"}

    instance, issues = load_dataclass(data, PhaseManifest)

    assert instance is None
    assert any("gate_by" in i.reason for i in issues)


def test_step_ids_must_be_unique_across_sequential_and_parallel_entries():
    data = {**VALID_MANIFEST, "steps": ["implement", {"parallel": ["implement", "test"]}]}

    instance, issues = load_dataclass(data, PhaseManifest)

    assert instance is None
    assert any("duplicate" in i.reason.lower() for i in issues)


def test_gate_by_is_optional():
    data = {k: v for k, v in VALID_MANIFEST.items() if k != "gate_by"}

    instance, issues = load_dataclass(data, PhaseManifest)

    assert issues == []
    assert instance.gate_by is None


def test_read_only_defaults_to_false():
    instance, issues = load_dataclass(VALID_MANIFEST, PhaseManifest)

    assert issues == []
    assert instance.read_only is False


def test_read_only_can_be_set_true():
    data = {**VALID_MANIFEST, "read_only": True}

    instance, issues = load_dataclass(data, PhaseManifest)

    assert issues == []
    assert instance.read_only is True


def test_mcp_tools_defaults_to_none_meaning_unrestricted():
    instance, issues = load_dataclass(VALID_MANIFEST, PhaseManifest)

    assert issues == []
    assert instance.mcp_tools is None


def test_mcp_tools_can_be_declared_as_a_list_of_glob_patterns():
    data = {**VALID_MANIFEST, "mcp_tools": ["mcp__github__*", "mcp__youtrack__get_issue"]}

    instance, issues = load_dataclass(data, PhaseManifest)

    assert issues == []
    assert instance.mcp_tools == ["mcp__github__*", "mcp__youtrack__get_issue"]


def test_mcp_tools_can_be_declared_as_an_empty_list_meaning_no_mcp_tools_allowed():
    data = {**VALID_MANIFEST, "mcp_tools": []}

    instance, issues = load_dataclass(data, PhaseManifest)

    assert issues == []
    assert instance.mcp_tools == []


def test_valid_step_file_loads_without_issues():
    data = {
        "id": "implement",
        "agent": "senior-developer",
        "model": "sonnet",
        "inputs": ["docs/BACKLOG.md"],
        "outputs": ["docs/HANDOVER.md"],
        "constraints": ["TDD required"],
    }

    instance, issues = load_dataclass(data, Step)

    assert issues == []
    assert instance.agent == "senior-developer"


def test_step_file_minimal_fields():
    data = {"id": "implement", "agent": "senior-developer"}

    instance, issues = load_dataclass(data, Step)

    assert issues == []
    assert instance.inputs is None
