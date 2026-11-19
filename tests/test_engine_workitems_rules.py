"""The rules every work-item provider shares (`ccpr.engine.workitems.rules`):
what an update may name, what an item must look like, how an update is merged
into the current item, and the refusals that depend on other items. A provider
supplies only its own lookups.
"""

import pytest

from ccpr.engine.workitems import rules
from ccpr.engine.workitems.provider import WorkItemValidationError


def test_update_accepts_every_item_field():
    rules.check_updatable_fields(
        {name: None for name in "title type state priority parent milestone sprint source depends_on body".split()}
    )


def test_update_refuses_unknown_fields_and_names_them_sorted():
    with pytest.raises(WorkItemValidationError, match=r"unknown field\(s\): assignee, id"):
        rules.check_updatable_fields({"id": "x", "title": "T", "assignee": "me"})


def _shape(**overrides):
    fields = dict(
        title="T",
        type="story",
        state="open",
        priority="low",
        parent=None,
        milestone=None,
        sprint=None,
        source=None,
        depends_on=(),
    )
    return rules.validate_shape("wi-1", **{**fields, **overrides})


def test_a_valid_shape_is_the_work_item_with_every_given_field():
    item = _shape(parent="wi-9", milestone="v1", sprint="S 1", source="idea", depends_on=("wi-2",), type="task")

    assert (item.id, item.title, item.type, item.parent, item.milestone, item.sprint, item.source) == (
        "wi-1",
        "T",
        "task",
        "wi-9",
        "v1",
        "S 1",
        "idea",
    )
    assert item.depends_on == ["wi-2"]


def test_an_unknown_type_state_or_priority_is_refused_with_the_field_path():
    for field in ("type", "state", "priority"):
        with pytest.raises(WorkItemValidationError, match=f"^{field}: "):
            _shape(**{field: "nonsense"})


def test_an_epic_with_a_parent_is_refused():
    with pytest.raises(WorkItemValidationError, match="parent"):
        _shape(type="epic", parent="wi-9")


# -- merge_update -------------------------------------------------------------


def _current():
    return rules.validate_shape(
        "wi-1",
        title="Old",
        type="story",
        state="open",
        priority="low",
        parent="wi-9",
        milestone="v1",
        sprint="S 1",
        source="idea",
        depends_on=["wi-2"],
    )


def test_a_field_not_given_keeps_its_current_value():
    merged = rules.merge_update(_current(), {"title": "New"})

    assert merged == {
        "title": "New",
        "type": "story",
        "state": "open",
        "priority": "low",
        "parent": "wi-9",
        "milestone": "v1",
        "sprint": "S 1",
        "source": "idea",
        "depends_on": ["wi-2"],
    }


def test_an_optional_field_given_as_none_is_cleared():
    merged = rules.merge_update(_current(), {"parent": None, "milestone": None, "sprint": None, "source": None})

    assert (merged["parent"], merged["milestone"], merged["sprint"], merged["source"]) == (None,) * 4


def test_depends_on_given_as_none_or_empty_clears_it_and_a_list_replaces_it():
    assert rules.merge_update(_current(), {"depends_on": None})["depends_on"] == []
    assert rules.merge_update(_current(), {"depends_on": []})["depends_on"] == []
    assert rules.merge_update(_current(), {"depends_on": ("wi-3", "wi-4")})["depends_on"] == ["wi-3", "wi-4"]


def test_the_body_is_not_part_of_the_merged_fields():
    assert "body" not in rules.merge_update(_current(), {"body": "text"})
