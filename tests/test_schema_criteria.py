"""Tests for the criterion schema (tagged union on `type`).

Criteria are shared by recipes (`dod`) and phase manifests (`exit`),
each a document check of one of four kinds.
"""

import json
from pathlib import Path

import pytest

from ccpr.schema.criteria import (
    ArtifactCriterion,
    CommandCriterion,
    Criterion,
    InboxCriterion,
    LandedCriterion,
    ManualCriterion,
    ReviewCriterion,
    SprintBranchCriterion,
    UnchangedCriterion,
    WorkItemsCriterion,
    workitems_check_requires_epic_work_item,
    workitems_check_requires_milestone,
)
from ccpr.schema.loader import load_dataclass


def test_artifact_criterion_requires_path_or_check():
    data = {"type": "artifact"}

    instance, issues = load_dataclass(data, ArtifactCriterion)

    assert instance is None
    assert any("path" in i.reason and "check" in i.reason for i in issues)


def test_artifact_criterion_with_path_only_is_valid():
    data = {"type": "artifact", "path": "docs/HANDOVER.md"}

    instance, issues = load_dataclass(data, ArtifactCriterion)

    assert issues == []
    assert instance == ArtifactCriterion(type="artifact", path="docs/HANDOVER.md")


def test_artifact_criterion_defaults_fresh_head_to_false():
    data = {"type": "artifact", "path": "docs/HANDOVER.md"}

    instance, issues = load_dataclass(data, ArtifactCriterion)

    assert issues == []
    assert instance.fresh_head is False


def test_artifact_criterion_fresh_head_requires_a_path():
    data = {"type": "artifact", "check": "the report is current", "fresh_head": True}

    instance, issues = load_dataclass(data, ArtifactCriterion)

    assert instance is None
    assert any("fresh_head" in i.reason and "path" in i.reason for i in issues)


def test_artifact_criterion_sections_defaults_to_none():
    data = {"type": "artifact", "path": "docs/HANDOVER.md"}

    instance, issues = load_dataclass(data, ArtifactCriterion)

    assert issues == []
    assert instance.sections is None


def test_artifact_criterion_sections_loads_as_a_list_of_strings():
    data = {"type": "artifact", "path": "docs/REVIEW.md", "sections": ["Critical", "Verdict"]}

    instance, issues = load_dataclass(data, ArtifactCriterion)

    assert issues == []
    assert instance.sections == ["Critical", "Verdict"]


def test_artifact_criterion_sections_rejects_a_non_list_value():
    data = {"type": "artifact", "path": "docs/REVIEW.md", "sections": "Critical"}

    instance, issues = load_dataclass(data, ArtifactCriterion)

    assert instance is None
    assert any(i.field_path == "sections" for i in issues)


def test_command_criterion_requires_run():
    data = {"type": "command"}

    instance, issues = load_dataclass(data, CommandCriterion)

    assert instance is None
    assert any(i.field_path == "run" for i in issues)


def test_review_criterion_defaults_fresh_to_false():
    data = {"type": "review", "by": "code-reviewer", "check": "no criticals open"}

    instance, issues = load_dataclass(data, ReviewCriterion)

    assert issues == []
    assert instance.fresh is False


def test_manual_criterion_loads():
    data = {"type": "manual", "check": "PO signed off"}

    instance, issues = load_dataclass(data, ManualCriterion)

    assert issues == []
    assert instance == ManualCriterion(type="manual", check="PO signed off")


def test_workitems_criterion_loads_a_known_check():
    data = {"type": "workitems", "check": "epic-done"}

    instance, issues = load_dataclass(data, WorkItemsCriterion)

    assert issues == []
    assert instance == WorkItemsCriterion(type="workitems", check="epic-done")


def test_workitems_criterion_rejects_an_unknown_check():
    data = {"type": "workitems", "check": "epic-completed"}

    instance, issues = load_dataclass(data, WorkItemsCriterion)

    assert instance is None
    assert any(i.field_path == "check" for i in issues)


def test_workitems_criterion_requires_check():
    data = {"type": "workitems"}

    instance, issues = load_dataclass(data, WorkItemsCriterion)

    assert instance is None
    assert any(i.field_path == "check" for i in issues)


def test_inbox_criterion_loads_with_nothing_but_its_type():
    instance, issues = load_dataclass({"type": "inbox"}, InboxCriterion)

    assert issues == []
    assert instance == InboxCriterion(type="inbox")


def test_sprint_branch_criterion_loads_with_nothing_but_its_type():
    instance, issues = load_dataclass({"type": "sprint-branch"}, SprintBranchCriterion)

    assert issues == []
    assert instance == SprintBranchCriterion(type="sprint-branch")


def test_landed_criterion_loads_with_nothing_but_its_type():
    instance, issues = load_dataclass({"type": "landed"}, LandedCriterion)

    assert issues == []
    assert instance == LandedCriterion(type="landed")


LANDED_DOC_CLAIMS = [
    "A commit on the integration branch that only changes another run's outputs "
    "(review report, triage note, retro, test environment record, agent memory) "
    "does not count as a change the run branch lacks.",
    "In a definition of done the criterion is checked before the suite and again after it,",
    "and the second result is the one recorded.",
]


def _landed_schema_description():
    schema_path = Path(__file__).resolve().parent.parent / "schemas" / "recipe.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    return " ".join(schema["$defs"]["LandedCriterion"]["description"].split())


@pytest.mark.parametrize("claim", LANDED_DOC_CLAIMS)
def test_landed_criterion_docstring_states_each_claim(claim):
    assert claim in " ".join(LandedCriterion.__doc__.split())


@pytest.mark.parametrize("claim", LANDED_DOC_CLAIMS)
def test_landed_criterion_schema_description_states_each_claim(claim):
    assert claim in _landed_schema_description()


def test_criterion_union_dispatches_on_type_field():
    from dataclasses import dataclass

    @dataclass
    class Wrapper:
        items: list[Criterion]

    data = {
        "items": [
            {"type": "artifact", "check": "x"},
            {"type": "command", "run": "tests"},
            {"type": "review", "by": "code-reviewer", "check": "y"},
            {"type": "manual", "check": "z"},
            {"type": "workitems", "check": "milestone-exists"},
            {"type": "inbox"},
            {"type": "sprint-branch"},
            {"type": "unchanged", "paths": ["docs/"]},
            {"type": "landed"},
        ]
    }

    instance, issues = load_dataclass(data, Wrapper)

    assert issues == []
    assert [type(item).__name__ for item in instance.items] == [
        "ArtifactCriterion",
        "CommandCriterion",
        "ReviewCriterion",
        "ManualCriterion",
        "WorkItemsCriterion",
        "InboxCriterion",
        "SprintBranchCriterion",
        "UnchangedCriterion",
        "LandedCriterion",
    ]


def test_unchanged_criterion_loads_with_its_paths():
    data = {"type": "unchanged", "paths": ["docs/", "setup.cfg"]}

    instance, issues = load_dataclass(data, UnchangedCriterion)

    assert issues == []
    assert instance == UnchangedCriterion(type="unchanged", paths=["docs/", "setup.cfg"])


def test_unchanged_criterion_requires_at_least_one_path():
    instance, issues = load_dataclass({"type": "unchanged", "paths": []}, UnchangedCriterion)

    assert instance is None
    assert any("paths" in i.reason for i in issues)


@pytest.mark.parametrize("path", ["", "/etc", "../outside", "docs/../../x"])
def test_unchanged_criterion_rejects_a_path_that_leaves_the_project(path):
    instance, issues = load_dataclass({"type": "unchanged", "paths": [path]}, UnchangedCriterion)

    assert instance is None
    assert any("paths" in i.reason for i in issues)


@pytest.mark.parametrize("check", ["sprint-planned", "sprint-done"])
def test_workitems_criterion_loads_the_sprint_checks(check):
    instance, issues = load_dataclass({"type": "workitems", "check": check}, WorkItemsCriterion)

    assert issues == []
    assert instance == WorkItemsCriterion(type="workitems", check=check)


@pytest.mark.parametrize("check", ["sprint-planned", "sprint-done"])
def test_the_sprint_checks_need_an_epic_work_item_but_no_milestone(check):
    assert workitems_check_requires_epic_work_item(check)
    assert not workitems_check_requires_milestone(check)


def test_workitems_criterion_loads_milestone_released_and_it_needs_a_milestone_but_no_epic():
    instance, issues = load_dataclass({"type": "workitems", "check": "milestone-released"}, WorkItemsCriterion)

    assert issues == []
    assert instance == WorkItemsCriterion(type="workitems", check="milestone-released")
    assert workitems_check_requires_milestone("milestone-released")
    assert not workitems_check_requires_epic_work_item("milestone-released")
