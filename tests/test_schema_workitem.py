"""Tests for the work-item/milestone dataclasses (`ccpr.schema.workitem`):
intra-document rules (`validate()`), enforced independently of which
provider ever loads or writes the document.
"""

import typing

from ccpr.schema.loader import load_dataclass
from ccpr.schema.workitem import (
    OPEN_STATES,
    TERMINAL_STATES,
    Milestone,
    MilestonesFile,
    SprintsFile,
    WorkItem,
    dependency_problems,
    WorkItemState,
)

VALID_STORY = {
    "id": "wi-a1b2c3",
    "title": "Implement the login form",
    "type": "story",
    "state": "open",
    "priority": "medium",
}


def test_a_minimal_story_loads_cleanly():
    instance, issues = load_dataclass(VALID_STORY, WorkItem)

    assert issues == []
    assert instance == WorkItem(**VALID_STORY)


def test_an_epic_may_not_have_a_parent():
    instance, issues = load_dataclass({**VALID_STORY, "type": "epic", "parent": "wi-000000"}, WorkItem)

    assert instance is None
    assert any("epic must not have a parent" in i.reason for i in issues)


def test_an_epic_with_no_parent_is_valid():
    instance, issues = load_dataclass({**VALID_STORY, "type": "epic"}, WorkItem)

    assert issues == []
    assert instance.type == "epic"


def test_a_story_may_have_a_parent():
    instance, issues = load_dataclass({**VALID_STORY, "parent": "wi-000000"}, WorkItem)

    assert issues == []
    assert instance.parent == "wi-000000"


def test_unknown_type_is_rejected():
    _instance, issues = load_dataclass({**VALID_STORY, "type": "feature"}, WorkItem)

    assert any(i.field_path == "type" for i in issues)


def test_unknown_state_is_rejected():
    _instance, issues = load_dataclass({**VALID_STORY, "state": "in_review"}, WorkItem)

    assert any(i.field_path == "state" for i in issues)


def test_unknown_field_is_rejected():
    _instance, issues = load_dataclass({**VALID_STORY, "assignee": "olli"}, WorkItem)

    assert any(i.field_path == "assignee" and i.reason == "unknown field" for i in issues)


# -- Milestone --------------------------------------------------------


def test_a_milestone_with_no_target_is_valid():
    instance, issues = load_dataclass({"name": "Sprint 24"}, Milestone)

    assert issues == []
    assert instance.target is None


def test_a_milestone_with_a_valid_iso_date_target_is_valid():
    instance, issues = load_dataclass({"name": "Sprint 24", "target": "2026-09-30"}, Milestone)

    assert issues == []
    assert instance.target == "2026-09-30"


def test_a_malformed_target_is_rejected():
    _instance, issues = load_dataclass({"name": "Sprint 24", "target": "30.09.2026"}, Milestone)

    assert any("ISO date" in i.reason for i in issues)


def test_a_calendar_invalid_target_is_rejected():
    _instance, issues = load_dataclass({"name": "Sprint 24", "target": "2026-02-30"}, Milestone)

    assert any("not a valid calendar date" in i.reason for i in issues)


def test_milestones_file_defaults_to_an_empty_list():
    instance, issues = load_dataclass({}, MilestonesFile)

    assert issues == []
    assert instance.milestones == []


def test_milestones_file_loads_a_list_of_milestones():
    instance, issues = load_dataclass(
        {"milestones": [{"name": "Sprint 24"}, {"name": "Sprint 25", "target": "2026-10-14"}]},
        MilestonesFile,
    )

    assert issues == []
    assert [m.name for m in instance.milestones] == ["Sprint 24", "Sprint 25"]


# --- OPEN_STATES / TERMINAL_STATES (IC-17 fix pass, L1) ---------------------


def test_open_and_terminal_states_partition_the_full_state_literal():
    """The single source of truth for "open" vs "terminal": every other
    module (`ccpr.engine.gate`, `ccpr.commands.workitem_view`,
    `ccpr.engine.runs`, `ccpr.commands.workitem_cmd.STATE_CHOICES`)
    imports these two instead of redeclaring the same four strings.

    Checked here as a test rather than a module-level `assert` (IC-17
    fix pass #2, item 7): a bare `assert` in production code vanishes
    entirely under `python -O`, silently dropping this guard exactly
    when it matters least to lose it.
    """
    assert set(OPEN_STATES) | set(TERMINAL_STATES) == set(typing.get_args(WorkItemState))
    assert set(OPEN_STATES).isdisjoint(TERMINAL_STATES)


# --- sprints ------------------------------------------------------------------


def test_a_work_item_has_no_sprint_by_default():
    instance, issues = load_dataclass(
        {"id": "wi-1", "title": "T", "type": "task", "state": "open", "priority": "low"}, WorkItem
    )

    assert issues == []
    assert instance.sprint is None


def test_a_work_item_loads_a_single_sprint_name():
    instance, issues = load_dataclass(
        {"id": "wi-1", "title": "T", "type": "task", "state": "open", "priority": "low", "sprint": "APP Sprint 3"},
        WorkItem,
    )

    assert issues == []
    assert instance.sprint == "APP Sprint 3"


def test_sprints_file_defaults_to_an_empty_list():
    instance, issues = load_dataclass({}, SprintsFile)

    assert issues == []
    assert instance.sprints == []


def test_sprints_file_loads_a_list_of_sprints():
    instance, issues = load_dataclass({"sprints": [{"name": "APP Sprint 1"}, {"name": "APP Sprint 2"}]}, SprintsFile)

    assert issues == []
    assert [s.name for s in instance.sprints] == ["APP Sprint 1", "APP Sprint 2"]


def test_resolved_is_open_work_between_in_progress_and_done():
    # "built, reviewed, waiting for acceptance" is not finished: every
    # open-vs-closed check keys off OPEN_STATES, so resolved belongs there.
    assert "resolved" in typing.get_args(WorkItemState)
    assert "resolved" in OPEN_STATES
    assert "resolved" not in TERMINAL_STATES


# --- depends_on (IC-128 pass 2) ---------------------------------------------


def test_depends_on_defaults_to_no_dependencies_and_loads_a_list_of_ids():
    plain, plain_issues = load_dataclass(VALID_STORY, WorkItem)
    with_deps, issues = load_dataclass({**VALID_STORY, "depends_on": ["wi-000001", "wi-000002"]}, WorkItem)

    assert plain_issues == [] and plain.depends_on == []
    assert issues == [] and with_deps.depends_on == ["wi-000001", "wi-000002"]


def test_an_item_must_not_depend_on_itself():
    _instance, issues = load_dataclass({**VALID_STORY, "depends_on": [VALID_STORY["id"]]}, WorkItem)

    assert any(i.field_path == "<root>" and "itself" in i.reason for i in issues)


def test_a_dependency_listed_twice_is_rejected():
    _instance, issues = load_dataclass({**VALID_STORY, "depends_on": ["wi-000001", "wi-000001"]}, WorkItem)

    assert any("more than once" in i.reason for i in issues)


def test_dependency_problems_report_unknown_ids():
    problems = dependency_problems({"a": ["ghost"], "b": []})

    assert [(p.item_id, "ghost" in p.reason) for p in problems] == [("a", True)]


def test_dependency_problems_report_a_cycle_naming_its_path():
    problems = dependency_problems({"a": ["b"], "b": ["c"], "c": ["a"], "d": ["a"]})

    assert len(problems) == 1
    assert problems[0].involved == frozenset({"a", "b", "c"})
    assert "a -> b -> c -> a" in problems[0].reason


def test_dependency_problems_accept_a_diamond_and_a_cross_epic_chain():
    assert dependency_problems({"a": ["b", "c"], "b": ["d"], "c": ["d"], "d": []}) == []


def test_dependency_problems_report_a_self_dependency():
    problems = dependency_problems({"a": ["a"]})

    assert [(p.item_id, p.involved) for p in problems] == [("a", frozenset({"a"}))]


def test_ready_is_open_work_between_open_and_in_progress():
    # "can be built without a human": not started, so not finished.
    assert "ready" in typing.get_args(WorkItemState)
    assert "ready" in OPEN_STATES
    assert "ready" not in TERMINAL_STATES
