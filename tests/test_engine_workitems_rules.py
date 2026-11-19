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


# -- check_retype_away_from_epic --------------------------------------------


def test_retyping_an_epic_away_is_refused_while_children_still_name_it_and_lists_them_sorted():
    with pytest.raises(WorkItemValidationError) as raised:
        rules.check_retype_away_from_epic("wi-e", "epic", "story", lambda: ["wi-b", "wi-a"])

    assert (
        str(raised.value) == "type: cannot change 'wi-e' away from epic while wi-a, wi-b still reference it as parent"
    )


def test_retyping_an_epic_without_children_is_allowed():
    rules.check_retype_away_from_epic("wi-e", "epic", "story", lambda: [])


@pytest.mark.parametrize(("current", "candidate"), [("story", "task"), ("epic", "epic"), ("task", "epic")])
def test_children_are_looked_up_only_when_an_epic_is_retyped_away(current, candidate):
    def children():
        raise AssertionError("the children must not be looked up")

    rules.check_retype_away_from_epic("wi-e", current, candidate, children)


# -- filter_items -------------------------------------------------------------


def _listed(item_id, **fields):
    from ccpr.engine.workitems.provider import Item

    shape = dict(
        title="T", type="task", state="open", priority="low", parent=None, milestone=None, sprint=None, source=None
    )
    return Item(fields=rules.validate_shape(item_id, **{**shape, **fields}), body="")


def _ids(items):
    return [item.fields.id for item in items]


def test_filter_items_without_a_filter_keeps_every_item_sorted_by_id():
    items = [_listed("wi-b"), _listed("wi-a")]

    assert _ids(rules.filter_items(items)) == ["wi-a", "wi-b"]


def test_filter_items_matches_each_filter_by_exact_value_and_all_of_them_together():
    items = [
        _listed("wi-1", parent="wi-e", milestone="v1", state="done", sprint="S 1"),
        _listed("wi-2", parent="wi-e", milestone="v1", state="open", sprint="S 1"),
        _listed("wi-3", parent="wi-f", milestone="v2", state="done", sprint="S 2"),
    ]

    assert _ids(rules.filter_items(items, epic="wi-e")) == ["wi-1", "wi-2"]
    assert _ids(rules.filter_items(items, milestone="v2")) == ["wi-3"]
    assert _ids(rules.filter_items(items, state="done")) == ["wi-1", "wi-3"]
    assert _ids(rules.filter_items(items, sprint="S 1")) == ["wi-1", "wi-2"]
    assert _ids(rules.filter_items(items, epic="wi-e", state="done", sprint="S 1", milestone="v1")) == ["wi-1"]
    assert _ids(rules.filter_items(items, epic="wi-f", state="open")) == []


# -- cross references ---------------------------------------------------------


def test_a_parent_must_exist_and_be_an_epic():
    rules.check_parent("wi-e", "epic")

    with pytest.raises(WorkItemValidationError) as unknown:
        rules.check_parent("wi-x", None)
    with pytest.raises(WorkItemValidationError) as not_an_epic:
        rules.check_parent("wi-s", "story")

    assert str(unknown.value) == "parent: unknown work item 'wi-x'"
    assert str(not_an_epic.value) == "parent: 'wi-s' is not an epic (type='story')"


def test_a_milestone_must_exist():
    rules.check_milestone_known("v1", known=True)

    with pytest.raises(WorkItemValidationError) as raised:
        rules.check_milestone_known("v9", known=False)

    assert str(raised.value) == "milestone: unknown milestone 'v9'"


def test_a_sprint_must_exist():
    rules.check_sprint_known("S 1", known=True)

    with pytest.raises(WorkItemValidationError) as raised:
        rules.check_sprint_known("S 9", known=False)

    assert str(raised.value) == "sprint: unknown sprint 'S 9'"


# -- the identifier shape -----------------------------------------------------


def test_the_youtrack_id_check_and_the_config_use_one_identifier_pattern():
    from ccpr.engine.workitems import youtrack
    from ccpr.schema import config

    assert youtrack.IDENTIFIER_RE is config.IDENTIFIER_RE
    assert config.IDENTIFIER_RE.pattern == r"\A[A-Za-z0-9_-]+\Z"
