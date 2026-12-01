"""What closing a run writes into the body of its bound work item: acceptance
boxes ticked only after a passed gate, and a close note for every close.
"""

from types import SimpleNamespace

import pytest

from ccpr.engine import gate, gitops, runs, workitems
from ccpr.engine.workitems.files import FilesWorkItemProvider
from ccpr.engine.workitems.youtrack import YouTrackWorkItemProvider
from ccpr.schema.config import WorkItemsConfig
from ccpr.schema.criteria import CommandCriterion, ManualCriterion

from _engine_test_helpers import FILES_WORK_ITEMS_CONFIG, commit_all, init_repo, make_resolution, record_verdict
from test_engine_gate import _config, _fail_three_times, _manifest, _open_item, _resolution
from _youtrack_fake import _FakeYouTrack, make_config

BODY = (
    "Intro line\n"
    "\n"
    "## Acceptance criteria\n"
    "- [ ] first box\n"
    "  * [ ] indented star box\n"
    "- [x] already ticked\n"
    "-[ ] not a box (no space after dash)\n"
    "text with - [ ] inside stays\n"
    "\n"
    "```\n"
    "- [ ] in a fence still counts as a line\n"
    "```\n"
    "Last line\n"
)
TICKED = (
    "Intro line\n"
    "\n"
    "## Acceptance criteria\n"
    "- [x] first box\n"
    "  * [x] indented star box\n"
    "- [x] already ticked\n"
    "-[ ] not a box (no space after dash)\n"
    "text with - [ ] inside stays\n"
    "\n"
    "```\n"
    "- [x] in a fence still counts as a line\n"
    "```\n"
    "Last line\n"
)
TODAY = "2026-01-02"


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    import datetime

    class _Date(datetime.date):
        @classmethod
        def today(cls):
            return cls.fromisoformat(TODAY)

    monkeypatch.setattr("ccpr.engine.itemflow.date", _Date)


@pytest.fixture(params=["files", "youtrack"])
def tracker(request, project, monkeypatch):
    """`(config, provider)` of one provider kind; the YouTrack one talks to an in-memory fake."""
    if request.param == "files":
        return FILES_WORK_ITEMS_CONFIG, FilesWorkItemProvider(project)
    fake = _FakeYouTrack()
    monkeypatch.setattr(
        YouTrackWorkItemProvider,
        "from_config",
        classmethod(
            lambda cls, root, config, *, project_key=None: cls(
                root, config.youtrack, token=fake.token, request_json=fake
            )
        ),
    )
    config = WorkItemsConfig(provider="youtrack", youtrack=make_config())
    return config, workitems.get_provider(project, config)


def _start_with_item(project, tracker, body=BODY):
    config, provider = tracker
    item = provider.create_item(title="t", type="task", priority="medium", body=body)
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    state = runs.start(resolution, "bugfix", project, work_item=item.fields.id, work_items_config=config)
    return state, item.fields.id


def _body(tracker, item_id):
    return tracker[1].get_item(item_id).body.rstrip("\n") + "\n"


def test_closing_with_acceptance_ticking_ticks_every_open_box_and_appends_the_note(project, tracker):
    state, item_id = _start_with_item(project, tracker)

    runs.close(
        project,
        state.run,
        "done",
        work_items_config=tracker[0],
        mirror="done",
        close_note="Closed by it.",
        tick_acceptance=True,
    )

    assert _body(tracker, item_id) == TICKED + f"\n- {TODAY}: Closed by it.\n"
    assert tracker[1].get_item(item_id).fields.state == "done"


def test_closing_without_ticking_appends_the_note_and_leaves_every_box(project, tracker):
    state, item_id = _start_with_item(project, tracker)

    runs.close(project, state.run, "done", work_items_config=tracker[0], mirror="done", close_note="Closed by it.")

    assert _body(tracker, item_id) == BODY + f"\n- {TODAY}: Closed by it.\n"


def test_the_note_goes_under_a_notes_heading_when_the_body_ends_in_a_managed_section(project, tracker):
    body = "- [ ] box\n\n## Open Questions\n\n- 2025-01-01: why?\n"
    state, item_id = _start_with_item(project, tracker, body)

    runs.close(
        project,
        state.run,
        "done",
        work_items_config=tracker[0],
        mirror="done",
        close_note="Closed.",
        tick_acceptance=True,
    )

    assert _body(tracker, item_id) == (
        f"- [x] box\n\n## Open Questions\n\n- 2025-01-01: why?\n\n## Notes\n\n- {TODAY}: Closed.\n"
    )


def test_an_abort_style_close_appends_an_ended_note_and_ticks_nothing(project, tracker):
    state, item_id = _start_with_item(project, tracker)

    runs.close(project, state.run, "aborted", work_items_config=tracker[0], mirror="open")

    assert _body(tracker, item_id) == BODY + f"\n- {TODAY}: Run {state.run} ended: aborted.\n"
    assert tracker[1].get_item(item_id).fields.state == "open"


def test_the_ended_note_is_written_although_the_item_is_not_in_progress(project, tracker):
    state, item_id = _start_with_item(project, tracker)
    tracker[1].set_state(item_id, "open")

    runs.close(project, state.run, "aborted", work_items_config=tracker[0], mirror="open")

    assert _body(tracker, item_id) == BODY + f"\n- {TODAY}: Run {state.run} ended: aborted.\n"


def test_a_close_without_a_mirror_request_leaves_the_body_alone(project, tracker):
    state, item_id = _start_with_item(project, tracker)

    runs.close(project, state.run, "handoff-done", work_items_config=tracker[0], close_note="x", tick_acceptance=True)

    assert tracker[1].get_item(item_id).body == BODY


def test_a_run_without_a_work_item_needs_no_tracker_for_the_note(project):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)

    runs.close(project, state.run, "done", mirror="done", close_note="x", tick_acceptance=True)

    assert runs.load_run(project, state.run).status == "closed"


def test_a_failed_body_write_closes_the_run_and_names_the_way_out(project, monkeypatch):
    state, item_id = _start_with_item(project, (FILES_WORK_ITEMS_CONFIG, FilesWorkItemProvider(project)))
    real = FilesWorkItemProvider(project)

    def _boom(item_id, **fields):
        raise workitems.WorkItemError("simulated tracker failure")

    real_update = real.update_item

    def _boom_on_body(item_id, **fields):
        if "body" in fields:
            raise workitems.WorkItemError("simulated tracker failure")
        return real_update(item_id, **fields)

    monkeypatch.setattr(real, "update_item", _boom_on_body)
    monkeypatch.setattr(runs.workitems, "get_provider", lambda project_root, config, **_: real)

    with pytest.raises(runs.WorkItemMirrorError) as excinfo:
        runs.close(
            project,
            state.run,
            "done",
            work_items_config=FILES_WORK_ITEMS_CONFIG,
            mirror="done",
            close_note="Closed by it.",
            tick_acceptance=True,
        )

    assert runs.load_run(project, state.run).status == "closed"
    message = str(excinfo.value)
    assert f"ccpr item note {item_id} 'Closed by it.'" in message
    assert "acceptance boxes" in message


def test_a_failed_body_write_without_ticking_does_not_mention_boxes(project, monkeypatch):
    state, item_id = _start_with_item(project, (FILES_WORK_ITEMS_CONFIG, FilesWorkItemProvider(project)))
    real = FilesWorkItemProvider(project)

    def _boom(item_id, **fields):
        raise workitems.WorkItemError("simulated tracker failure")

    real_update = real.update_item

    def _boom_on_body(item_id, **fields):
        if "body" in fields:
            raise workitems.WorkItemError("simulated tracker failure")
        return real_update(item_id, **fields)

    monkeypatch.setattr(real, "update_item", _boom_on_body)
    monkeypatch.setattr(runs.workitems, "get_provider", lambda project_root, config, **_: real)

    with pytest.raises(runs.WorkItemMirrorError) as excinfo:
        runs.close(project, state.run, "aborted", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror="open")

    assert f"ccpr item note {item_id} 'Run {state.run} ended: aborted.'" in str(excinfo.value)
    assert "acceptance boxes" not in str(excinfo.value)


class _FailingProvider:
    """A provider whose state change fails with `failure`."""

    def __init__(self, failure):
        self._failure = failure

    def get_item(self, item_id):
        return SimpleNamespace(fields=SimpleNamespace(state="in-progress"))

    def set_state(self, item_id, state):
        raise self._failure


def _mirror_failure_message(project, failure):
    state, item_id = _start_with_item(project, (FILES_WORK_ITEMS_CONFIG, FilesWorkItemProvider(project)))
    with pytest.raises(runs.WorkItemMirrorError) as caught:
        runs.close(project, state.run, "aborted", provider=_FailingProvider(failure), mirror="open")
    return str(caught.value), state.run, item_id


def test_a_failed_item_commit_says_the_commit_failed_and_names_the_item_set_way_out(project):
    message, run_id, item_id = _mirror_failure_message(project, gitops.GitError("git commit failed: hook rejected"))

    assert message == (
        f"run {run_id!r} closed, but the commit of work item {item_id!r} failed: git commit failed: hook rejected -- "
        f"fix that cause, then run `ccpr item set {item_id} --state open`, then "
        f"`ccpr item note {item_id} 'Run {run_id} ended: aborted.'` from the main session or a human terminal"
    )


def test_a_tracker_failure_still_says_to_fix_the_tracker(project):
    message, run_id, item_id = _mirror_failure_message(project, workitems.WorkItemError("tracker down"))

    assert message == (
        f"run {run_id!r} closed, but updating work item {item_id!r} to 'open' failed: tracker down -- fix the "
        f"tracker, then run `ccpr item set {item_id} --state open`, then "
        f"`ccpr item note {item_id} 'Run {run_id} ended: aborted.'` from the main session or a human terminal"
    )


# -- the gate: which close ticks ---------------------------------------------------------------------


def _dod_run(project, item_body, dod):
    build = _manifest("build")
    resolution = _resolution("pb", ["build"], {"build": build}, dod=dod, work_item_mode="optional")
    config = _config(commands={"checks": "false"})
    item = FilesWorkItemProvider(project).create_item(title="t", type="task", priority="medium", body=item_body)
    state = runs.start(resolution, "pb", project, work_item=item.fields.id, work_items_config=config.work_items)
    return resolution, config, state, item.fields.id


def test_a_passed_dod_ticks_the_boxes_and_notes_the_run_without_a_review_report(project):
    resolution, config, state, item_id = _dod_run(project, BODY, [ManualCriterion(type="manual", check="ship it")])
    record_verdict(resolution, project, state.run, config, judgements={})

    record_verdict(resolution, project, state.run, config, judgements={"dod[0]": (True, "shipped")})

    item = FilesWorkItemProvider(project).get_item(item_id)
    assert item.body == TICKED + f"\n- {TODAY}: Closed by run {state.run}: definition of done passed.\n"
    assert item.fields.state == "done"


def test_a_passed_dod_names_the_review_report_when_it_exists(project):
    resolution, config, state, item_id = _dod_run(project, BODY, [ManualCriterion(type="manual", check="ship it")])
    reviews = project / ".ccpr-docs" / "reviews"
    reviews.mkdir(parents=True)
    (reviews / f"{state.run}-review.md").write_text("review\n")
    commit_all(project, "add review")
    record_verdict(resolution, project, state.run, config, judgements={})

    record_verdict(resolution, project, state.run, config, judgements={"dod[0]": (True, "shipped")})

    assert FilesWorkItemProvider(project).get_item(item_id).body == (
        TICKED
        + f"\n- {TODAY}: Closed by run {state.run}: definition of done passed; "
        + f"review report .ccpr-docs/reviews/{state.run}-review.md.\n"
    )


def test_pass_with_conditions_at_dod_scope_ticks_nothing_and_notes_the_linked_items(project):
    resolution, config, state, item_id = _dod_run(project, BODY, [CommandCriterion(type="command", run="checks")])
    record_verdict(resolution, project, state.run, config, judgements={})
    decision = _fail_three_times(resolution, project, state.run, config)
    linked = _open_item(project)

    gate.decide(resolution, project, state.run, decision.id, "pass-with-conditions", items=[linked], config=config)

    item = FilesWorkItemProvider(project).get_item(item_id)
    assert item.body == BODY + f"\n- {TODAY}: Closed by run {state.run}: pass-with-conditions; items {linked}.\n"
    assert item.fields.state == "done"


def test_abort_through_a_gate_decision_ticks_nothing_and_notes_the_end(project):
    resolution, config, state, item_id = _dod_run(project, BODY, [CommandCriterion(type="command", run="checks")])
    record_verdict(resolution, project, state.run, config, judgements={})
    decision = _fail_three_times(resolution, project, state.run, config)

    gate.decide(resolution, project, state.run, decision.id, "abort", config=config)

    assert FilesWorkItemProvider(project).get_item(item_id).body == (
        BODY + f"\n- {TODAY}: Run {state.run} ended: aborted.\n"
    )


def test_abandon_ticks_nothing_and_notes_the_end(project):
    state, item_id = _start_with_item(project, (FILES_WORK_ITEMS_CONFIG, FilesWorkItemProvider(project)))

    runs.abandon(project, state.run, "no longer needed", work_items_config=FILES_WORK_ITEMS_CONFIG)

    assert FilesWorkItemProvider(project).get_item(item_id).body == (
        BODY + f"\n- {TODAY}: Run {state.run} ended: abandoned.\n"
    )


def test_ticking_keeps_the_line_endings_and_a_missing_final_newline():
    from ccpr.engine import itemflow

    assert itemflow.with_ticked_boxes("- [ ] a\r\n\t* [ ] b\r\n- [ ] c") == "- [x] a\r\n\t* [x] b\r\n- [x] c"


# -- a concurrent edit between the read and the write of the close note ------------------------------


class _RacingAfterMirror:
    """Wraps a provider; once the state mirror has run, every `get_item` is followed by a concurrent
    writer: `race(inner, item_id, n)` with n counting from 1. With `times`, only the first `times` reads race."""

    def __init__(self, inner, race, times=1):
        self._inner = inner
        self._race = race
        self._left = times
        self._armed = False
        self.reads = 0

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def set_state(self, item_id, state):
        result = self._inner.set_state(item_id, state)
        self._armed = True
        return result

    def get_item(self, item_id):
        item = self._inner.get_item(item_id)
        if self._armed and (self._left is None or self._left > 0):
            if self._left is not None:
                self._left -= 1
            self.reads += 1
            self._race(self._inner, item_id, self.reads)
        return item


def _close_racing(project, monkeypatch, tracker, state, race, *, times=1, tick=True):
    racing = _RacingAfterMirror(tracker[1], race, times)
    monkeypatch.setattr(runs.workitems, "get_provider", lambda project_root, config, **_: racing)
    return runs.close(
        project,
        state.run,
        "done",
        work_items_config=tracker[0],
        mirror="done",
        close_note="Closed by it.",
        tick_acceptance=tick,
    )


def _concurrent_edit(inner, item_id, n):
    inner.update_item(item_id, body=inner.get_item(item_id).body.rstrip() + f"\n\nCONCURRENT EDIT {n}\n")


def test_a_concurrent_edit_during_the_close_note_survives_together_with_the_note(project, tracker, monkeypatch):
    state, item_id = _start_with_item(project, tracker, "Base.\n")

    _close_racing(project, monkeypatch, tracker, state, _concurrent_edit, tick=False)

    assert _body(tracker, item_id) == f"Base.\n\nCONCURRENT EDIT 1\n\n- {TODAY}: Closed by it.\n"


def test_a_box_added_concurrently_during_the_close_note_is_ticked_with_the_others(project, tracker, monkeypatch):
    state, item_id = _start_with_item(project, tracker, "- [ ] one\n")

    def add_box(inner, item_id, n):
        inner.update_item(item_id, body=inner.get_item(item_id).body.rstrip() + "\n- [ ] two\n")

    _close_racing(project, monkeypatch, tracker, state, add_box)

    assert _body(tracker, item_id) == f"- [x] one\n- [x] two\n\n- {TODAY}: Closed by it.\n"


@pytest.mark.parametrize("tick", [False, True])
def test_a_body_that_keeps_changing_closes_the_run_and_the_error_has_the_way_out_but_no_retry(
    project, tracker, monkeypatch, tick
):
    state, item_id = _start_with_item(project, tracker, "- [ ] one\n")

    with pytest.raises(runs.WorkItemMirrorError) as excinfo:
        _close_racing(project, monkeypatch, tracker, state, _concurrent_edit, times=None, tick=tick)

    message = str(excinfo.value)
    assert runs.load_run(project, state.run).status == "closed"
    assert "kept changing" in message
    assert f"ccpr item note {item_id} 'Closed by it.'" in message
    assert "run the command again" not in message
    assert f"someone edited the item at the same time; run `ccpr item note {item_id} 'Closed by it.'` again" in message
    assert "fix the cause" not in message
    assert (f"ccpr item set {item_id} --body-file <file>" in message) is tick
