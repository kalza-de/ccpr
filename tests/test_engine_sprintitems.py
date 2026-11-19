"""`ccpr.engine.sprintitems`: which item of the sprint is built next, and why
each of the others is not. Pickable = in the sprint, `ready`, every dependency `done`.
"""

import pytest

from _sprint_test_helpers import add_sprint
from ccpr.engine import sprintitems
from ccpr.engine.workitems.files import FilesWorkItemProvider

SPRINT = "T Sprint 1"


@pytest.fixture
def provider(tmp_path):
    provider = FilesWorkItemProvider(tmp_path)
    add_sprint(provider, SPRINT)
    return provider


def _add(provider, title, *, state="ready", priority="medium", depends_on=None, sprint=SPRINT, body=""):
    return provider.create_item(
        title=title, type="story", priority=priority, state=state, sprint=sprint, depends_on=depends_on, body=body
    ).fields.id


def test_the_next_item_is_a_ready_item_of_the_sprint(provider):
    item_id = _add(provider, "A")

    result = sprintitems.next_item(provider, SPRINT)

    assert result.item.fields.id == item_id
    assert result.remaining == []


def test_items_come_by_priority_then_id(provider):
    _add(provider, "low", priority="low")
    high_b = _add(provider, "high b", priority="high")
    _add(provider, "critical", priority="critical")
    first = sprintitems.next_item(provider, SPRINT).item

    assert first.fields.title == "critical"
    provider.update_item(first.fields.id, state="done")
    assert sprintitems.next_item(provider, SPRINT).item.fields.id == high_b


def test_equal_priorities_are_ordered_by_id(provider):
    ids = sorted([_add(provider, "x"), _add(provider, "y"), _add(provider, "z")])

    assert sprintitems.next_item(provider, SPRINT).item.fields.id == ids[0]


def test_an_item_of_another_sprint_or_none_is_not_picked(provider):
    add_sprint(provider, "T Sprint 2")
    _add(provider, "elsewhere", sprint="T Sprint 2")
    _add(provider, "nowhere", sprint=None)

    result = sprintitems.next_item(provider, SPRINT)

    assert result.item is None and result.remaining == []


def test_an_item_waits_until_every_dependency_is_done(provider):
    first = _add(provider, "first", state="in-progress")
    second = _add(provider, "second", depends_on=[first])

    waiting = sprintitems.next_item(provider, SPRINT)

    assert waiting.item is None
    reasons = {r.id: r.reason for r in waiting.remaining}
    assert reasons[second] == f"depends on {first} (in-progress)"
    provider.update_item(first, state="done")
    assert sprintitems.next_item(provider, SPRINT).item.fields.id == second


def test_a_dependency_that_is_wont_do_or_outside_the_sprint_still_counts_by_its_state(provider):
    dropped = _add(provider, "dropped", state="wont-do", sprint=None)
    waiting = _add(provider, "waiting", depends_on=[dropped])

    result = sprintitems.next_item(provider, SPRINT)

    assert result.item is None
    assert [r.reason for r in result.remaining] == [f"depends on {dropped} (wont-do)"]
    assert result.remaining[0].id == waiting


def test_an_open_item_is_not_pickable_and_says_whether_it_has_questions(provider):
    plain = _add(provider, "plain", state="open")
    asked = _add(
        provider, "asked", state="open", body="X.\n\n## Open Questions\n\n- 2026-10-04: Which?\n- 2026-10-05: Why?\n"
    )

    result = sprintitems.next_item(provider, SPRINT)

    assert result.item is None
    reasons = {r.id: r.reason for r in result.remaining}
    assert "not ready" in reasons[plain]
    assert "2 open question(s)" in reasons[asked]


def test_in_progress_and_resolved_items_are_not_pickable_and_say_why(provider):
    started = _add(provider, "started", state="in-progress")
    built = _add(provider, "built", state="resolved")

    result = sprintitems.next_item(provider, SPRINT)

    assert result.item is None
    reasons = {r.id: r.reason for r in result.remaining}
    assert "in-progress" in reasons[started]
    assert "waiting for acceptance" in reasons[built]


def test_finished_items_are_not_listed_as_remaining(provider):
    _add(provider, "done", state="done")
    _add(provider, "dropped", state="wont-do")

    result = sprintitems.next_item(provider, SPRINT)

    assert result.item is None and result.remaining == []


def test_the_picked_item_is_not_in_remaining_but_the_blocked_ones_are(provider):
    ready = _add(provider, "ready")
    blocked = _add(provider, "blocked", depends_on=[ready])
    open_one = _add(provider, "open", state="open")

    result = sprintitems.next_item(provider, SPRINT)

    assert result.item.fields.id == ready
    assert {r.id for r in result.remaining} == {blocked, open_one}


def test_an_answered_question_is_history_not_a_blocker_in_the_reasons(provider):
    body = "X.\n\n## Answered Questions\n\n- 2026-10-04: Which? -- Answer: this\n"
    item_id = _add(provider, "answered", state="open", body=body)

    result = sprintitems.next_item(provider, SPRINT)

    reason = {r.id: r.reason for r in result.remaining}[item_id]
    assert "not ready" in reason and "open question" not in reason


def test_a_dependency_missing_from_the_projects_listing_blocks_without_being_fetched(provider):
    class _Listing:
        def __init__(self, inner):
            self._inner = inner

        def list_items(self, **filters):
            return self._inner.list_items(**filters)

        def get_item(self, item_id):
            raise AssertionError(f"{item_id} must not be fetched")

    item_id = _add(provider, "needs another project's issue", state="ready")
    stored = provider.get_item(item_id)
    stored.fields.depends_on = ["OTHER-7"]  # as a tracker link to another project reads back

    class _WithForeignDependency(_Listing):
        def list_items(self, **filters):
            return [stored if i.fields.id == item_id else i for i in self._inner.list_items(**filters)]

    result = sprintitems.next_item(_WithForeignDependency(provider), SPRINT)

    assert result.item is None
    assert result.remaining[0].reason == "depends on OTHER-7 (unknown: not an item of this project)"
