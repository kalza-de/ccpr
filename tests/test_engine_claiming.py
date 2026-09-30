"""Claiming a work item: the run's state mirror also sets and releases the
assignee (see docs/adr/0002-work-items-and-conditional-gate-passes.md).

The tracker is an in-memory stand-in on top of the `files` provider, which
has no assignees of its own.
"""

import pytest

from ccpr.engine import runs, workitems
from _claiming_test_helpers import AssigneeProvider
from _engine_test_helpers import (
    FILES_WORK_ITEMS_CONFIG,
    commit_all,
    git,
    init_repo,
    make_resolution,
    make_work_item,
)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


@pytest.fixture
def ccpr_root(tmp_path):
    root = tmp_path / "ccpr"
    init_repo(root)
    (root / "README.md").write_text("ccpr\n")
    commit_all(root, "ccpr base")
    return root


@pytest.fixture
def tracker(project, monkeypatch):
    provider = AssigneeProvider(project)
    monkeypatch.setattr(runs.workitems, "get_provider", lambda project_root, config, **_: provider)
    return provider


def _head(project):
    return git(project, "rev-parse", "HEAD").strip()


def _start(project, ccpr_root, item_id, **kwargs):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    return runs.start(
        resolution, "bugfix", project, ccpr_root, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG, **kwargs
    )


def _close(project, run_id, mirror):
    return runs.close(project, run_id, "result", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror=mirror)


# -- start ---------------------------------------------------------------


def test_start_assigns_the_item_to_the_acting_login(project, ccpr_root, tracker):
    item_id = make_work_item(project, state="open")

    _start(project, ccpr_root, item_id)

    assert tracker.get_item(item_id).fields.state == "in-progress"
    assert tracker.get_item(item_id).assignee == "me"


def test_start_without_a_login_sets_no_assignee_and_does_not_fail(project, ccpr_root, tracker):
    tracker.login = None
    item_id = make_work_item(project, state="open")

    _start(project, ccpr_root, item_id)

    assert tracker.get_item(item_id).fields.state == "in-progress"
    assert tracker.assignee_writes == []


def test_start_keeps_the_run_and_reports_a_rejected_login_as_a_mirror_error(project, ccpr_root, tracker):
    tracker.rejected_logins = {"me"}
    item_id = make_work_item(project, state="open")

    with pytest.raises(runs.WorkItemMirrorError) as excinfo:
        _start(project, ccpr_root, item_id)

    assert "rejected login 'me'" in str(excinfo.value)
    assert f"ccpr item set {item_id}" in str(excinfo.value)
    assert len(runs.list_open(project).runs) == 1


# -- close ---------------------------------------------------------------


def test_a_run_closed_with_the_dod_passed_leaves_the_assignee(project, ccpr_root, tracker):
    item_id = make_work_item(project, state="open")
    state = _start(project, ccpr_root, item_id)

    _close(project, state.run, "done")

    assert tracker.get_item(item_id).fields.state == "done"
    assert tracker.get_item(item_id).assignee == "me"


def test_an_aborted_run_clears_the_assignee_when_it_is_still_the_acting_login(project, ccpr_root, tracker):
    item_id = make_work_item(project, state="open")
    state = _start(project, ccpr_root, item_id)

    _close(project, state.run, "open")

    assert tracker.get_item(item_id).fields.state == "open"
    assert tracker.get_item(item_id).assignee is None


def test_an_aborted_run_leaves_state_and_assignee_alone_when_someone_else_holds_the_item(
    project, ccpr_root, tracker
):
    item_id = make_work_item(project, state="open")
    state = _start(project, ccpr_root, item_id)
    tracker.assignees[item_id] = "someone-else"
    tracker.assignee_writes.clear()

    warnings = _close(project, state.run, "open")

    assert tracker.get_item(item_id).fields.state == "in-progress"
    assert tracker.get_item(item_id).assignee == "someone-else"
    assert tracker.assignee_writes == []
    assert len(warnings) == 1
    assert item_id in warnings[0]
    assert "left 'in-progress'" in warnings[0]
    assert "assigned to 'someone-else'" in warnings[0]


def test_an_aborted_run_recognises_its_own_login_ignoring_case(project, ccpr_root, tracker):
    item_id = make_work_item(project, state="open")
    state = _start(project, ccpr_root, item_id)
    tracker.assignees[item_id] = "ME"

    _close(project, state.run, "open")

    assert tracker.get_item(item_id).fields.state == "open"
    assert tracker.get_item(item_id).assignee is None


def test_an_aborted_run_resets_an_unassigned_item(project, ccpr_root, tracker):
    item_id = make_work_item(project, state="open")
    state = _start(project, ccpr_root, item_id)
    tracker.assignees.pop(item_id)

    _close(project, state.run, "open")

    assert tracker.get_item(item_id).fields.state == "open"


def test_an_abort_reads_the_login_before_it_writes_anything(project, ccpr_root, tracker, monkeypatch):
    item_id = make_work_item(project, state="open")
    state = _start(project, ccpr_root, item_id)

    def _broken():
        raise workitems.WorkItemError("credentials file is broken")

    monkeypatch.setattr(tracker, "acting_login", _broken)

    with pytest.raises(runs.WorkItemMirrorError):
        _close(project, state.run, "open")

    assert tracker.get_item(item_id).fields.state == "in-progress"
    assert tracker.get_item(item_id).assignee == "me"


def test_an_abort_names_the_assignee_step_when_only_clearing_it_fails(project, ccpr_root, tracker):
    item_id = make_work_item(project, state="open")
    state = _start(project, ccpr_root, item_id)
    tracker.rejected_logins = {None}

    with pytest.raises(runs.WorkItemMirrorError) as excinfo:
        _close(project, state.run, "open")

    message = str(excinfo.value)
    assert "clear the assignee" in message
    assert item_id in message
    assert "ccpr item set" not in message
    assert tracker.get_item(item_id).fields.state == "open"


def test_an_aborted_run_leaves_the_assignee_while_another_run_is_still_open(project, ccpr_root, tracker):
    item_id = make_work_item(project, state="open")
    first = _start(project, ccpr_root, item_id)
    second = _start(project, ccpr_root, item_id)

    _close(project, first.run, "open")

    assert tracker.get_item(item_id).assignee == "me"

    _close(project, second.run, "open")

    assert tracker.get_item(item_id).assignee is None


def test_an_aborted_run_without_a_login_clears_nothing(project, ccpr_root, tracker):
    item_id = make_work_item(project, state="open")
    state = _start(project, ccpr_root, item_id)
    tracker.login = None
    tracker.assignee_writes.clear()

    warnings = _close(project, state.run, "open")

    assert tracker.assignee_writes == []
    assert tracker.get_item(item_id).fields.state == "in-progress"
    assert len(warnings) == 1
    assert "'me'" in warnings[0]


# -- bind ----------------------------------------------------------------


def _later_run(project, ccpr_root):
    resolution = make_resolution("planning", ["p0", "p1"], work_item_mode="later")
    return resolution, runs.start(resolution, "planning", project, ccpr_root)


def _bind(resolution, project, run_id, item_id, **kwargs):
    return runs.bind_work_item(
        resolution, project, run_id, item_id, work_items_config=FILES_WORK_ITEMS_CONFIG, **kwargs
    )


def test_bind_assigns_an_unassigned_item_to_the_acting_login(project, ccpr_root, tracker):
    item_id = make_work_item(project, type="epic", state="open")
    resolution, state = _later_run(project, ccpr_root)

    _bind(resolution, project, state.run, item_id)

    assert tracker.get_item(item_id).assignee == "me"


def test_bind_on_an_item_assigned_to_someone_else_is_refused_without_writing(project, ccpr_root, tracker):
    item_id = make_work_item(project, type="epic", state="open")
    tracker.assignees[item_id] = "someone-else"
    resolution, state = _later_run(project, ccpr_root)
    head_before = _head(project)

    with pytest.raises(runs.WorkItemClaimedError):
        _bind(resolution, project, state.run, item_id)

    assert runs.load_run(project, state.run).work_item is None
    assert _head(project) == head_before
    assert tracker.get_item(item_id).fields.state == "open"
    assert tracker.get_item(item_id).assignee == "someone-else"


def test_bind_with_take_over_takes_the_item_over(project, ccpr_root, tracker):
    item_id = make_work_item(project, type="epic", state="in-progress")
    tracker.assignees[item_id] = "someone-else"
    resolution, state = _later_run(project, ccpr_root)

    _bind(resolution, project, state.run, item_id, take_over=True)

    assert runs.load_run(project, state.run).work_item == item_id
    assert tracker.get_item(item_id).assignee == "me"


def test_bind_on_an_in_progress_item_nobody_here_works_on_is_refused(project, ccpr_root, tracker):
    item_id = make_work_item(project, type="epic", state="in-progress")
    resolution, state = _later_run(project, ccpr_root)

    with pytest.raises(runs.WorkItemClaimedError):
        _bind(resolution, project, state.run, item_id)


def test_bind_reads_the_login_before_it_writes_anything(project, ccpr_root, tracker, monkeypatch):
    item_id = make_work_item(project, type="epic", state="open")
    resolution, state = _later_run(project, ccpr_root)
    head_before = _head(project)

    def _broken():
        raise workitems.WorkItemError("credentials file is broken")

    monkeypatch.setattr(tracker, "acting_login", _broken)

    with pytest.raises(workitems.WorkItemError):
        _bind(resolution, project, state.run, item_id)

    assert runs.load_run(project, state.run).work_item is None
    assert _head(project) == head_before


# -- the warning on start ---------------------------------------------------


def _seed(project, tracker, *, state, assignee=None):
    item_id = make_work_item(project, state=state)
    if assignee is not None:
        tracker.assignees[item_id] = assignee
    return item_id


def _assert_refused_without_writing(project, ccpr_root, tracker, item_id, **kwargs):
    head_before = _head(project)
    open_before = runs.list_open(project).runs
    state_before = tracker.get_item(item_id).fields.state
    tracker.assignee_writes.clear()

    with pytest.raises(runs.WorkItemClaimedError) as excinfo:
        _start(project, ccpr_root, item_id, **kwargs)

    assert runs.list_open(project).runs == open_before
    assert _head(project) == head_before
    assert tracker.get_item(item_id).fields.state == state_before
    assert tracker.assignee_writes == []
    return str(excinfo.value)


@pytest.mark.parametrize(
    ("state", "assignee"),
    [("open", None), ("open", "me"), ("in-progress", "me")],
)
def test_start_goes_ahead_without_a_question(project, ccpr_root, tracker, state, assignee):
    item_id = _seed(project, tracker, state=state, assignee=assignee)

    _start(project, ccpr_root, item_id)

    assert tracker.get_item(item_id).fields.state == "in-progress"
    assert tracker.get_item(item_id).assignee == "me"


def test_start_on_an_open_item_assigned_to_someone_else_is_refused(project, ccpr_root, tracker):
    item_id = _seed(project, tracker, state="open", assignee="someone-else")

    message = _assert_refused_without_writing(project, ccpr_root, tracker, item_id)

    assert item_id in message
    assert "open" in message
    assert "'someone-else'" in message
    assert "human must confirm" in message
    assert "--take-over" in message


@pytest.mark.parametrize("assignee", [None, "someone-else"])
def test_start_on_an_in_progress_item_no_run_here_works_on_is_refused(project, ccpr_root, tracker, assignee):
    item_id = _seed(project, tracker, state="in-progress", assignee=assignee)

    message = _assert_refused_without_writing(project, ccpr_root, tracker, item_id)

    assert "in-progress" in message
    assert "--take-over" in message
    if assignee is None:
        assert "assigned" not in message


@pytest.mark.parametrize(("assignee", "expected"), [(None, "me"), ("me", "me")])
def test_start_on_an_in_progress_item_a_local_open_run_works_on_goes_ahead(
    project, ccpr_root, tracker, assignee, expected
):
    item_id = _seed(project, tracker, state="open")
    _start(project, ccpr_root, item_id)
    if assignee is None:
        tracker.assignees.pop(item_id, None)
    else:
        tracker.assignees[item_id] = assignee

    second = _start(project, ccpr_root, item_id)

    assert len(runs.list_open(project).runs) == 2
    assert second.work_item == item_id
    assert tracker.get_item(item_id).assignee == expected


def test_a_local_open_run_does_not_let_a_start_through_on_an_item_assigned_to_someone_else(
    project, ccpr_root, tracker
):
    item_id = _seed(project, tracker, state="open")
    _start(project, ccpr_root, item_id)
    tracker.assignees[item_id] = "someone-else"

    _assert_refused_without_writing(project, ccpr_root, tracker, item_id)

    assert tracker.get_item(item_id).assignee == "someone-else"


def test_the_assignee_comparison_ignores_case(project, ccpr_root, tracker):
    item_id = _seed(project, tracker, state="in-progress", assignee="ME")

    _start(project, ccpr_root, item_id)

    assert tracker.get_item(item_id).fields.state == "in-progress"
    assert len(runs.list_open(project).runs) == 1


def test_a_closed_run_no_longer_counts_as_working_on_the_item(project, ccpr_root, tracker):
    item_id = _seed(project, tracker, state="open")
    state = _start(project, ccpr_root, item_id)
    runs.close(project, state.run, "result")
    tracker.assignees.pop(item_id)

    _assert_refused_without_writing(project, ccpr_root, tracker, item_id)


@pytest.mark.parametrize(
    ("state", "assignee"),
    [("open", "someone-else"), ("in-progress", "someone-else"), ("in-progress", None)],
)
def test_take_over_starts_and_assigns_the_acting_login(project, ccpr_root, tracker, state, assignee):
    item_id = _seed(project, tracker, state=state, assignee=assignee)

    _start(project, ccpr_root, item_id, take_over=True)

    assert tracker.get_item(item_id).fields.state == "in-progress"
    assert tracker.get_item(item_id).assignee == "me"


def test_without_a_login_every_assignee_counts_as_someone_else(project, ccpr_root, tracker):
    tracker.login = None
    item_id = _seed(project, tracker, state="open", assignee="me")

    _assert_refused_without_writing(project, ccpr_root, tracker, item_id)


def test_without_a_login_an_unassigned_open_item_starts(project, ccpr_root, tracker):
    tracker.login = None
    item_id = _seed(project, tracker, state="open")

    _start(project, ccpr_root, item_id)

    assert tracker.get_item(item_id).fields.state == "in-progress"


def test_start_on_a_done_item_is_still_refused_as_a_closed_item(project, ccpr_root, tracker):
    item_id = _seed(project, tracker, state="done", assignee="me")

    with pytest.raises(runs.WorkItemClosedError):
        _start(project, ccpr_root, item_id)


def _bound_run_whose_item_changed_hands(project, ccpr_root, tracker):
    item_id = make_work_item(project, type="epic", state="open")
    resolution, state = _later_run(project, ccpr_root)
    _bind(resolution, project, state.run, item_id)
    # The claim was undone in the tracker and a colleague took the item.
    tracker.update_item(item_id, state="open")
    tracker.assignees[item_id] = "someone-else"
    return resolution, state, item_id


def test_a_repeated_bind_does_not_overwrite_an_assignee_who_is_someone_else(project, ccpr_root, tracker):
    resolution, state, item_id = _bound_run_whose_item_changed_hands(project, ccpr_root, tracker)

    _bind(resolution, project, state.run, item_id)

    assert tracker.get_item(item_id).fields.state == "in-progress"
    assert tracker.get_item(item_id).assignee == "someone-else"


def test_a_repeated_bind_with_take_over_overwrites_the_assignee(project, ccpr_root, tracker):
    resolution, state, item_id = _bound_run_whose_item_changed_hands(project, ccpr_root, tracker)

    _bind(resolution, project, state.run, item_id, take_over=True)

    assert tracker.get_item(item_id).assignee == "me"
