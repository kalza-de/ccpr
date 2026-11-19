"""The narrow work-item transitions (`ccpr.engine.itemflow`): ask, resolve,
accept and reject change one thing each, by rule, instead of being free setters.
"""

import pytest

from _sprint_test_helpers import add_sprint
from ccpr.engine import itemflow
from ccpr.engine.workitems import WorkItemKeptChangingError, WorkItemValidationError
from ccpr.engine.workitems.provider import WorkItemNotFoundError
from ccpr.engine.workitems.files import FilesWorkItemProvider
from ccpr.engine.workitems.youtrack import YouTrackWorkItemProvider
from ccpr.schema.sections import section_entries

from test_engine_workitems_youtrack import _FakeYouTrack, make_config

TODAY = "2026-10-04"


@pytest.fixture
def provider(tmp_path):
    return FilesWorkItemProvider(tmp_path)


def _item(provider, *, state="in-progress", sprint=True, body="Build it.\n"):
    if sprint:
        add_sprint(provider, "T Sprint 1")
    item = provider.create_item(
        title="Story", type="story", priority="low", state=state, sprint="T Sprint 1" if sprint else None, body=body
    )
    return item.fields.id


# -- ask -------------------------------------------------------------------


def test_ask_appends_a_dated_question_under_a_new_open_questions_section_and_reopens_the_item(provider):
    item_id = _item(provider, state="in-progress")

    result = itemflow.ask(provider, item_id, "Which table?", today=TODAY)

    assert result.fields.state == "open"
    assert result.body == "Build it.\n\n## Open Questions\n\n- 2026-10-04: Which table?\n"
    assert provider.get_item(item_id).body == result.body


@pytest.mark.parametrize("state", ["ready", "in-progress", "resolved"])
def test_ask_sets_every_working_state_back_to_open(provider, state):
    item_id = _item(provider, state=state)

    assert itemflow.ask(provider, item_id, "Why?", today=TODAY).fields.state == "open"


def test_ask_on_an_open_item_only_appends(provider):
    item_id = _item(provider, state="open")

    result = itemflow.ask(provider, item_id, "Why?", today=TODAY)

    assert result.fields.state == "open"
    assert "- 2026-10-04: Why?" in result.body


def test_ask_appends_to_an_existing_section_and_leaves_the_other_sections_alone(provider):
    body = "Intro.\n\n## Open Questions\n\n- 2026-10-01: Old?\n\n## Acceptance\n\n- must work\n"
    item_id = _item(provider, body=body)

    result = itemflow.ask(provider, item_id, "New?", today=TODAY)

    assert result.body == (
        "Intro.\n\n## Open Questions\n\n- 2026-10-01: Old?\n- 2026-10-04: New?\n\n## Acceptance\n\n- must work\n"
    )


def test_ask_collapses_a_multi_line_text_so_it_cannot_inject_a_heading(provider):
    item_id = _item(provider)

    result = itemflow.ask(provider, item_id, "First\n## Acceptance\nsecond", today=TODAY)

    assert "\n## Acceptance" not in result.body
    assert "- 2026-10-04: First ## Acceptance second" in result.body


@pytest.mark.parametrize("text", ["", "   \n\t"])
def test_ask_rejects_an_empty_question(provider, text):
    item_id = _item(provider)

    with pytest.raises(WorkItemValidationError, match="empty"):
        itemflow.ask(provider, item_id, text, today=TODAY)


def test_ask_rejects_a_question_over_the_length_limit(provider):
    item_id = _item(provider)

    with pytest.raises(WorkItemValidationError, match=str(itemflow.MAX_TEXT_LENGTH)):
        itemflow.ask(provider, item_id, "x" * (itemflow.MAX_TEXT_LENGTH + 1), today=TODAY)


@pytest.mark.parametrize("state", ["done", "wont-do"])
def test_ask_is_refused_on_a_finished_item(provider, state):
    item_id = _item(provider, state=state)

    with pytest.raises(WorkItemValidationError, match=state):
        itemflow.ask(provider, item_id, "Why?", today=TODAY)


def test_ask_is_refused_on_an_item_without_a_sprint(provider):
    item_id = _item(provider, sprint=False)

    with pytest.raises(WorkItemValidationError, match="sprint"):
        itemflow.ask(provider, item_id, "Why?", today=TODAY)


# -- resolve ---------------------------------------------------------------


def test_resolve_moves_in_progress_to_resolved(provider):
    item_id = _item(provider, state="in-progress")

    assert itemflow.resolve(provider, item_id).fields.state == "resolved"


@pytest.mark.parametrize("state", ["open", "ready", "resolved", "done", "wont-do"])
def test_resolve_is_refused_from_any_other_state(provider, state):
    item_id = _item(provider, state=state)

    with pytest.raises(WorkItemValidationError, match="in-progress"):
        itemflow.resolve(provider, item_id)

    assert provider.get_item(item_id).fields.state == state


# -- accept / reject ---------------------------------------------------------


def test_accept_moves_resolved_to_done(provider):
    item_id = _item(provider, state="resolved")

    assert itemflow.accept(provider, item_id).fields.state == "done"


@pytest.mark.parametrize("state", ["open", "ready", "in-progress", "done", "wont-do"])
def test_accept_and_reject_are_refused_from_any_state_but_resolved(provider, state):
    item_id = _item(provider, state=state)

    with pytest.raises(WorkItemValidationError, match="resolved"):
        itemflow.accept(provider, item_id)
    with pytest.raises(WorkItemValidationError, match="resolved"):
        itemflow.reject(provider, item_id, "No.", today=TODAY)


def test_reject_moves_resolved_back_to_in_progress_and_records_the_dated_reason_under_acceptance(provider):
    item_id = _item(provider, state="resolved", body="Build it.\n\n## Open Questions\n\n- 2026-10-01: Old?\n")

    result = itemflow.reject(provider, item_id, "Criterion 2 fails.", today=TODAY)

    assert result.fields.state == "in-progress"
    assert result.body == (
        "Build it.\n\n## Open Questions\n\n- 2026-10-01: Old?\n\n## Acceptance Log\n\n- 2026-10-04: Criterion 2 fails.\n"
    )


def test_reject_needs_a_reason(provider):
    item_id = _item(provider, state="resolved")

    with pytest.raises(WorkItemValidationError, match="empty"):
        itemflow.reject(provider, item_id, " ", today=TODAY)


# -- section handling: fences, line endings, trailing newline ------------------


def test_a_heading_inside_a_fenced_block_is_not_the_section_and_does_not_end_it(provider):
    body = "Intro.\n\n```\n## Open Questions\n- not a question\n```\n"
    item_id = _item(provider, body=body)

    result = itemflow.ask(provider, item_id, "Real?", today=TODAY)

    assert result.body == body + "\n## Open Questions\n\n- 2026-10-04: Real?\n"


def test_a_heading_inside_a_fence_does_not_end_the_section(provider):
    body = "## Open Questions\n\n- 2026-10-01: Old?\n\n```\n## Not a heading\n```\n\n## Notes\n\nx\n"
    item_id = _item(provider, body=body)

    result = itemflow.ask(provider, item_id, "New?", today=TODAY)

    assert result.body == (
        "## Open Questions\n\n- 2026-10-01: Old?\n\n```\n## Not a heading\n```\n- 2026-10-04: New?\n\n## Notes\n\nx\n"
    )


def test_a_crlf_body_gets_a_crlf_entry():
    # Pure function: the files provider reads bodies with universal newlines.
    body = "Intro.\r\n\r\n## Open Questions\r\n\r\n- old\r\n"

    result = itemflow._append_to_section(body, itemflow.QUESTIONS_HEADING, "- new")

    assert result == "Intro.\r\n\r\n## Open Questions\r\n\r\n- old\r\n- new\r\n"


def test_a_new_section_in_a_crlf_body_uses_crlf():
    result = itemflow._append_to_section("Intro.\r\nMore.\r\n", itemflow.QUESTIONS_HEADING, "- new")

    assert result == "Intro.\r\nMore.\r\n\r\n## Open Questions\r\n\r\n- new\r\n"


def test_a_body_without_a_trailing_newline_keeps_none():
    new_section = itemflow._append_to_section("Intro.", itemflow.QUESTIONS_HEADING, "- A")
    existing = itemflow._append_to_section("## Open Questions\n\n- old", itemflow.QUESTIONS_HEADING, "- B")

    assert new_section == "Intro.\n\n## Open Questions\n\n- A"
    assert existing == "## Open Questions\n\n- old\n- B"


def test_an_empty_body_gets_just_the_new_section(provider):
    item_id = _item(provider, body="")

    assert itemflow.ask(provider, item_id, "A?", today=TODAY).body == "## Open Questions\n\n- 2026-10-04: A?\n"


def test_a_heading_that_only_starts_like_the_section_creates_a_new_one(provider):
    item_id = _item(provider, body="## Open Questions (old)\n\n- x\n")

    result = itemflow.ask(provider, item_id, "New?", today=TODAY)

    assert result.body == "## Open Questions (old)\n\n- x\n\n## Open Questions\n\n- 2026-10-04: New?\n"


def test_reject_does_not_write_into_the_acceptance_criteria_section(provider):
    body = "## Acceptance\n\n- it works\n"
    item_id = _item(provider, state="resolved", body=body)

    result = itemflow.reject(provider, item_id, "It does not.", today=TODAY)

    assert result.body == body + "\n## Acceptance Log\n\n- 2026-10-04: It does not.\n"


# -- note ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("old_body", "expected"),
    [
        ("Build it.", "Build it.\n\n- 2026-10-04: Found X.\n"),
        ("Build it.\n", "Build it.\n\n- 2026-10-04: Found X.\n"),
        ("Build it.\n\n\n\n", "Build it.\n\n- 2026-10-04: Found X.\n"),
        ("", "- 2026-10-04: Found X.\n"),
        ("A.\n\n## Acceptance\n\n- ok\n", "A.\n\n## Acceptance\n\n- ok\n\n- 2026-10-04: Found X.\n"),
    ],
)
def test_note_appends_one_blank_line_and_a_dated_entry_after_the_old_body(provider, old_body, expected):
    item_id = _item(provider, body=old_body)

    result = itemflow.note(provider, item_id, "Found X.", today=TODAY)

    assert result.body == expected
    assert result.body.startswith(old_body.rstrip("\n"))
    assert provider.get_item(item_id).body == expected


def test_note_changes_no_field(provider):
    item_id = _item(provider, state="in-progress")
    before = provider.get_item(item_id).fields

    after = itemflow.note(provider, item_id, "Found X.", today=TODAY).fields

    assert after == before


def test_note_works_on_a_done_item_and_an_item_in_no_sprint(provider):
    item_id = _item(provider, state="done", sprint=False)

    result = itemflow.note(provider, item_id, "Late finding.", today=TODAY)

    assert result.fields.state == "done"
    assert result.body.endswith("\n\n- 2026-10-04: Late finding.\n")


@pytest.mark.parametrize("text", ["", "   \n ", "x" * (itemflow.MAX_TEXT_LENGTH + 1)])
def test_note_refuses_invalid_text_and_writes_nothing(provider, text):
    item_id = _item(provider, body="Build it.\n")

    with pytest.raises(WorkItemValidationError):
        itemflow.note(provider, item_id, text, today=TODAY)

    assert provider.get_item(item_id).body == "Build it.\n"


def test_note_folds_the_text_to_one_line(provider):
    item_id = _item(provider)

    result = itemflow.note(provider, item_id, "a\n## Heading\nb", today=TODAY)

    assert result.body.endswith("\n\n- 2026-10-04: a ## Heading b\n")


def test_note_on_an_unknown_item_raises_the_not_found_error(provider):
    with pytest.raises(WorkItemNotFoundError, match="no work item"):
        itemflow.note(provider, "wi-000000", "Hi.", today=TODAY)


@pytest.mark.parametrize(
    "heading", [itemflow.QUESTIONS_HEADING, itemflow.ANSWERED_HEADING, itemflow.ACCEPTANCE_HEADING]
)
def test_note_after_a_managed_last_section_starts_a_notes_section(provider, heading):
    old_body = f"Build it.\n\n{heading}\n\n- 2026-10-01: Earlier.\n"
    item_id = _item(provider, body=old_body)

    result = itemflow.note(provider, item_id, "Found X.", today=TODAY)

    assert result.body == f"{old_body}\n## Notes\n\n- 2026-10-04: Found X.\n"
    assert len(section_entries(result.body, heading)) == 1


def test_note_after_an_empty_open_questions_section_leaves_the_item_settable_ready(provider):
    item_id = _item(provider, state="open", body="Build it.\n\n## Open Questions\n")

    itemflow.note(provider, item_id, "Found X.", today=TODAY)

    assert provider.set_state(item_id, "ready").fields.state == "ready"


def test_note_after_another_last_section_adds_no_heading(provider):
    old_body = "A.\n\n## Open Questions\n\n- 2026-10-01: Q.\n\n## Acceptance\n\n- ok\n"
    item_id = _item(provider, body=old_body)

    result = itemflow.note(provider, item_id, "Found X.", today=TODAY)

    assert result.body == old_body + "\n- 2026-10-04: Found X.\n"


def test_note_after_a_notes_section_only_appends_the_entry(provider):
    old_body = "A.\n\n## Open Questions\n\n- 2026-10-01: Q.\n\n## Notes\n\n- 2026-10-02: Old.\n"
    item_id = _item(provider, body=old_body)

    result = itemflow.note(provider, item_id, "Found X.", today=TODAY)

    assert result.body == old_body + "\n- 2026-10-04: Found X.\n"


def test_note_ignores_a_managed_heading_inside_a_fence_at_the_end(provider):
    old_body = "A.\n\n```\n## Open Questions\n```\n"
    item_id = _item(provider, body=old_body)

    result = itemflow.note(provider, item_id, "Found X.", today=TODAY)

    assert result.body == old_body + "\n- 2026-10-04: Found X.\n"


# -- a concurrent edit between the read and the write ------------------------


class ChangingProvider:
    """Wraps a provider; right after a `get_item` returns, a concurrent writer replaces the body.
    With `times=None` it does so after every read."""

    def __init__(self, inner, times=1):
        self._inner = inner
        self._left = times
        self.edits = 0

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def get_item(self, item_id):
        item = self._inner.get_item(item_id)
        if self._left is None or self._left > 0:
            if self._left is not None:
                self._left -= 1
            self.edits += 1
            self._inner.update_item(item_id, body=f"{item.body.rstrip()}\n\nCONCURRENT EDIT {self.edits}\n")
        return item


@pytest.fixture(params=["files", "youtrack"])
def tracker_provider(request, tmp_path):
    if request.param == "files":
        return FilesWorkItemProvider(tmp_path)
    fake = _FakeYouTrack()
    return YouTrackWorkItemProvider(tmp_path, make_config(), token=fake.token, request_json=fake)


def _tracker_item(provider):
    add_sprint(provider, "TESTPROJ Sprint 1")
    item = provider.create_item(
        title="Story", type="story", priority="low", state="in-progress", sprint="TESTPROJ Sprint 1", body="Base.\n"
    )
    return item.fields.id


def test_note_keeps_a_concurrent_edit_and_appends_the_note_once(tracker_provider):
    item_id = _tracker_item(tracker_provider)
    racing = ChangingProvider(tracker_provider)

    itemflow.note(racing, item_id, "My note.", today=TODAY)

    assert tracker_provider.get_item(item_id).body.rstrip("\n") + "\n" == (
        "Base.\n\nCONCURRENT EDIT 1\n\n- 2026-10-04: My note.\n"
    )


def test_ask_keeps_a_concurrent_edit_and_appends_the_question_once(tracker_provider):
    item_id = _tracker_item(tracker_provider)
    racing = ChangingProvider(tracker_provider)

    result = itemflow.ask(racing, item_id, "My question?", today=TODAY)

    assert result.fields.state == "open"
    assert tracker_provider.get_item(item_id).body.rstrip("\n") + "\n" == (
        "Base.\n\nCONCURRENT EDIT 1\n\n## Open Questions\n\n- 2026-10-04: My question?\n"
    )


@pytest.mark.parametrize("action", ["note", "ask"])
def test_an_item_that_changes_on_every_read_is_not_written_after_three_attempts(tracker_provider, action):
    item_id = _tracker_item(tracker_provider)
    racing = ChangingProvider(tracker_provider, times=None)
    writes = []
    real_update = tracker_provider.update_item
    tracker_provider.update_item = lambda *a, **kw: writes.append((a, kw)) or real_update(*a, **kw)

    with pytest.raises(WorkItemKeptChangingError, match=rf"{item_id}.*kept changing.*run the command again"):
        getattr(itemflow, action)(racing, item_id, "Text.", today=TODAY)

    own_writes = [w for w in writes if "Text." in str(w)]
    assert own_writes == []
    assert racing.edits == 4  # the first read plus one re-read per attempt, three attempts


# -- a concurrent state or sprint change, and reject's concurrent edit ------------------------------


class RacingProvider:
    """Wraps a provider; right after the first `get_item` returns, `race(inner, item_id)` runs once."""

    def __init__(self, inner, race):
        self._inner = inner
        self._race = race

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def get_item(self, item_id):
        item = self._inner.get_item(item_id)
        race, self._race = self._race, None
        if race is not None:
            race(self._inner, item_id)
        return item


def _append_edit(inner, item_id):
    inner.update_item(item_id, body=inner.get_item(item_id).body.rstrip() + "\n\nCONCURRENT EDIT\n")


def _set_done(inner, item_id):
    inner.update_item(item_id, state="done")


def _edit_and_set(state):
    def race(inner, item_id):
        _append_edit(inner, item_id)
        inner.update_item(item_id, state=state)

    return race


def _leave_sprint(inner, item_id):
    inner.update_item(item_id, sprint=None)


def _snapshot(provider, item_id):
    item = provider.get_item(item_id)
    return item.fields.state, item.fields.sprint, item.body


def test_reject_keeps_a_concurrent_body_edit(provider):
    item_id = _item(provider, state="resolved", body="Base.\n")

    itemflow.reject(RacingProvider(provider, _append_edit), item_id, "No good.", today=TODAY)

    item = provider.get_item(item_id)
    assert item.fields.state == "in-progress"
    assert item.body.rstrip("\n") + "\n" == "Base.\n\nCONCURRENT EDIT\n\n## Acceptance Log\n\n- 2026-10-04: No good.\n"


def test_reject_refuses_an_item_set_done_after_the_first_read_and_writes_nothing(provider):
    item_id = _item(provider, state="resolved", body="Base.\n")

    with pytest.raises(
        WorkItemValidationError, match=rf"cannot reject '{item_id}': it is 'done', reject needs 'resolved'"
    ):
        itemflow.reject(RacingProvider(provider, _set_done), item_id, "No good.", today=TODAY)

    assert _snapshot(provider, item_id) == ("done", "T Sprint 1", "Base.\n")


@pytest.mark.parametrize("state", ["done", "wont-do"])
def test_ask_refuses_an_item_that_became_finished_together_with_a_body_edit(provider, state):
    item_id = _item(provider, body="Base.\n")

    with pytest.raises(WorkItemValidationError, match=rf"cannot ask on '{item_id}': it is '{state}', a finished item"):
        itemflow.ask(RacingProvider(provider, _edit_and_set(state)), item_id, "Which?", today=TODAY)

    assert _snapshot(provider, item_id) == (state, "T Sprint 1", "Base.\n\nCONCURRENT EDIT\n")


def test_ask_refuses_an_item_whose_state_alone_changed_to_done_after_the_first_read(provider):
    item_id = _item(provider, body="Base.\n")

    with pytest.raises(WorkItemValidationError, match=rf"cannot ask on '{item_id}': it is 'done'"):
        itemflow.ask(RacingProvider(provider, _set_done), item_id, "Which?", today=TODAY)

    assert _snapshot(provider, item_id) == ("done", "T Sprint 1", "Base.\n")


def test_ask_refuses_an_item_taken_out_of_its_sprint_after_the_first_read(provider):
    item_id = _item(provider, body="Base.\n")

    with pytest.raises(WorkItemValidationError, match=rf"cannot ask on '{item_id}': it is in no sprint"):
        itemflow.ask(RacingProvider(provider, _leave_sprint), item_id, "Which?", today=TODAY)

    assert _snapshot(provider, item_id) == ("in-progress", None, "Base.\n")
