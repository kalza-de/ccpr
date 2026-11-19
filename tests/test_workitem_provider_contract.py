"""What every `WorkItemProvider` does the same way, run against the `files`
provider and against the `youtrack` provider (backed by the in-memory fake).
A case here is a rule of the interface (`ccpr.engine.workitems.provider`), not
of one tracker; what only one tracker does stays in that provider's own tests.
The fake is a stand-in: this suite does not prove the fake answers like a live
tracker.
"""

import pytest

from _sprint_test_helpers import add_sprint
from _youtrack_fake import _FakeYouTrack, make_config
from ccpr.engine.workitems.files import FilesWorkItemProvider
from ccpr.engine.workitems.provider import (
    WorkItemNotFoundError,
    WorkItemValidationError,
)
from ccpr.engine.workitems.youtrack import YouTrackWorkItemProvider


@pytest.fixture(params=["files", "youtrack"])
def provider(request, tmp_path):
    if request.param == "files":
        return FilesWorkItemProvider(tmp_path)
    fake = _FakeYouTrack()
    config = make_config(state_map={**make_config().state_map, "ready": "Ready", "resolved": "Waiting"})
    return YouTrackWorkItemProvider(tmp_path, config, token=fake.token, request_json=fake)


def _create(provider, **overrides):
    fields = {"title": "A title", "type": "task", "priority": "low"}
    return provider.create_item(**{**fields, **overrides})


def _ids(items):
    return [item.fields.id for item in items]


# -- create / get -----------------------------------------------------------


def test_a_created_item_reads_back_with_the_fields_it_was_given(provider):
    created = _create(provider, title="Build it", type="story", priority="high", body="Details.\n")

    read = provider.get_item(created.fields.id)

    assert (read.fields.title, read.fields.type, read.fields.state, read.fields.priority) == (
        "Build it",
        "story",
        "open",
        "high",
    )
    assert read.body == "Details.\n"
    assert read.fields.id == created.fields.id


def test_a_created_item_keeps_its_source_and_dependencies(provider):
    first = _create(provider)

    second = _create(provider, source="an idea", depends_on=[first.fields.id])

    read = provider.get_item(second.fields.id)
    assert (read.fields.source, read.fields.depends_on) == ("an idea", [first.fields.id])


def test_getting_an_unknown_item_is_not_found(provider):
    with pytest.raises(WorkItemNotFoundError):
        provider.get_item("NOPE-1")


# -- list filters -----------------------------------------------------------


def test_list_items_filters_by_epic_milestone_state_and_sprint_and_sorts_by_id(provider):
    epic = _create(provider, type="epic")
    provider.create_milestone("v1")
    add_sprint(provider, "T Sprint 1")
    inside = _create(provider, parent=epic.fields.id, milestone="v1", sprint="T Sprint 1", state="in-progress")
    _create(provider)

    assert _ids(provider.list_items(epic=epic.fields.id)) == [inside.fields.id]
    assert _ids(provider.list_items(milestone="v1")) == [inside.fields.id]
    assert _ids(provider.list_items(sprint="T Sprint 1")) == [inside.fields.id]
    assert _ids(provider.list_items(state="in-progress")) == [inside.fields.id]
    assert _ids(provider.list_items(state="in-progress", sprint="T Sprint 9")) == []
    everything = _ids(provider.list_items())
    assert everything == sorted(everything) and len(everything) == 3


# -- update -----------------------------------------------------------------


def test_an_update_leaves_a_field_not_given_unchanged(provider):
    created = _create(provider, title="Old", source="idea")

    updated = provider.update_item(created.fields.id, title="New")

    assert (updated.fields.title, updated.fields.source, updated.fields.priority) == ("New", "idea", "low")
    assert provider.get_item(created.fields.id).fields.title == "New"


def test_an_update_given_none_clears_an_optional_field(provider):
    provider.create_milestone("v1")
    created = _create(provider, milestone="v1", source="idea")

    updated = provider.update_item(created.fields.id, milestone=None, source=None)

    assert (updated.fields.milestone, updated.fields.source) == (None, None)


def test_an_update_naming_an_unknown_field_is_refused(provider):
    created = _create(provider)

    with pytest.raises(WorkItemValidationError, match=r"unknown field\(s\): colour"):
        provider.update_item(created.fields.id, colour="blue")


def test_set_state_changes_only_the_state(provider):
    created = _create(provider, title="Keep")

    done = provider.set_state(created.fields.id, "done")

    assert (done.fields.state, done.fields.title) == ("done", "Keep")


def test_updating_an_unknown_item_is_not_found(provider):
    with pytest.raises(WorkItemNotFoundError):
        provider.update_item("NOPE-1", title="x")


# -- shape ------------------------------------------------------------------


@pytest.mark.parametrize("field", ["type", "state", "priority"])
def test_an_unknown_type_state_or_priority_is_refused_on_create(provider, field):
    with pytest.raises(WorkItemValidationError, match=f"{field}:"):
        _create(provider, **{field: "nonsense"})


def test_an_epic_cannot_have_a_parent(provider):
    epic = _create(provider, type="epic")

    with pytest.raises(WorkItemValidationError, match="parent"):
        _create(provider, type="epic", parent=epic.fields.id)


# -- cross references -------------------------------------------------------


def test_a_parent_must_be_an_epic(provider):
    story = _create(provider, type="story")

    with pytest.raises(WorkItemValidationError, match="is not an epic"):
        _create(provider, parent=story.fields.id)


def test_a_parent_must_exist(provider):
    with pytest.raises(WorkItemValidationError, match="parent: unknown work item"):
        _create(provider, parent="NOPE-1")


def test_a_milestone_must_exist(provider):
    with pytest.raises(WorkItemValidationError, match="milestone: unknown milestone 'v9'"):
        _create(provider, milestone="v9")


def test_a_sprint_must_exist(provider):
    with pytest.raises(WorkItemValidationError, match="sprint: unknown sprint 'T Sprint 9'"):
        _create(provider, sprint="T Sprint 9")


def test_an_update_refuses_an_unknown_milestone_and_changes_nothing(provider):
    created = _create(provider)

    with pytest.raises(WorkItemValidationError, match="unknown milestone"):
        provider.update_item(created.fields.id, milestone="v9")

    assert provider.get_item(created.fields.id).fields.milestone is None


def test_a_dependency_must_exist(provider):
    with pytest.raises(WorkItemValidationError, match="depends_on"):
        _create(provider, depends_on=["NOPE-1"])


def test_an_item_cannot_depend_on_itself_or_close_a_cycle(provider):
    first = _create(provider)
    second = _create(provider, depends_on=[first.fields.id])

    with pytest.raises(WorkItemValidationError, match="must not depend on itself"):
        provider.update_item(first.fields.id, depends_on=[first.fields.id])
    with pytest.raises(WorkItemValidationError, match="dependency cycle"):
        provider.update_item(first.fields.id, depends_on=[second.fields.id])


def test_an_epic_cannot_be_retyped_while_an_item_names_it_as_parent(provider):
    epic = _create(provider, type="epic")
    child = _create(provider, parent=epic.fields.id)

    with pytest.raises(WorkItemValidationError, match=f"away from epic while {child.fields.id} still reference"):
        provider.update_item(epic.fields.id, type="story")


def test_an_epic_without_children_can_be_retyped(provider):
    epic = _create(provider, type="epic")

    assert provider.update_item(epic.fields.id, type="story").fields.type == "story"


# -- ready ------------------------------------------------------------------

_ASKED = "Text.\n\n## Open Questions\n\n- 2026-10-04: Which table?\n"


def test_an_item_with_an_open_question_cannot_be_created_or_set_ready(provider):
    with pytest.raises(WorkItemValidationError, match="open question"):
        _create(provider, state="ready", body=_ASKED)
    created = _create(provider, body=_ASKED)

    with pytest.raises(WorkItemValidationError, match="open question"):
        provider.set_state(created.fields.id, "ready")

    assert provider.get_item(created.fields.id).fields.state == "open"


def test_an_item_without_open_questions_can_be_set_ready(provider):
    created = _create(provider, body="Text.\n")

    assert provider.set_state(created.fields.id, "ready").fields.state == "ready"


# -- milestones -------------------------------------------------------------


def test_a_created_milestone_is_listed_and_a_duplicate_is_refused(provider):
    created = provider.create_milestone("v1", target="2026-12-01", description="first")

    assert (created.name, created.target, created.description) == ("v1", "2026-12-01", "first")
    assert [m.name for m in provider.list_milestones()] == ["v1"]
    with pytest.raises(WorkItemValidationError, match="v1"):
        provider.create_milestone("v1")


def test_a_released_milestone_is_listed_as_released_and_cannot_be_released_again(provider):
    provider.create_milestone("v1")

    released = provider.release_milestone("v1")

    assert released.released is True
    assert {m.name: m.released for m in provider.list_milestones()} == {"v1": True}
    with pytest.raises(WorkItemValidationError, match="already released"):
        provider.release_milestone("v1")


def test_releasing_an_unknown_milestone_is_refused(provider):
    with pytest.raises(WorkItemValidationError, match="unknown milestone 'v9'"):
        provider.release_milestone("v9")


# -- sprints ----------------------------------------------------------------


def test_a_sprint_added_to_the_store_is_listed(provider):
    assert provider.list_sprints() == []

    add_sprint(provider, "T Sprint 1")

    assert [s.name for s in provider.list_sprints()] == ["T Sprint 1"]


def test_the_next_sprint_is_named_after_the_sprint_key_and_one_above_the_highest(provider):
    key = provider.sprint_key()
    add_sprint(provider, f"{key} Sprint 4")

    created = provider.create_next_sprint()

    assert created.name == f"{key} Sprint 5"
    assert [s.name for s in provider.list_sprints()] == [f"{key} Sprint 4", f"{key} Sprint 5"]


# -- states, health ---------------------------------------------------------


def test_a_provider_can_set_the_states_the_sprint_runner_needs(provider):
    provider.check_states_settable(["open", "in-progress", "done", "resolved"])


def test_health_check_reports_a_usable_provider_as_ok(provider):
    status = provider.health_check()

    assert status.ok is True
    assert status.detail
