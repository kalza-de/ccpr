"""Assigning a work item: the run's state mirror also sets the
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
    runs.close(project, run_id, "result", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror=mirror)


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


def test_an_aborted_run_resets_the_item_to_open_and_leaves_the_assignee(project, ccpr_root, tracker):
    item_id = make_work_item(project, state="open")
    state = _start(project, ccpr_root, item_id)

    _close(project, state.run, "open")

    assert tracker.get_item(item_id).fields.state == "open"
    assert tracker.get_item(item_id).assignee == "me"


def test_an_aborted_run_resets_an_item_assigned_to_someone_else_without_touching_assignees(
    project, ccpr_root, tracker
):
    item_id = make_work_item(project, state="open")
    state = _start(project, ccpr_root, item_id)
    tracker.assignees[item_id] = "someone-else"
    tracker.assignee_writes.clear()

    _close(project, state.run, "open")

    assert tracker.get_item(item_id).fields.state == "open"
    assert tracker.get_item(item_id).assignee == "someone-else"
    assert tracker.assignee_writes == []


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


def test_a_first_bind_on_an_item_in_progress_by_someone_else_assigns_the_acting_login(project, ccpr_root, tracker):
    item_id = make_work_item(project, type="epic", state="in-progress")
    tracker.assignees[item_id] = "someone-else"
    resolution, state = _later_run(project, ccpr_root)

    _bind(resolution, project, state.run, item_id)

    assert runs.load_run(project, state.run).work_item == item_id
    assert tracker.get_item(item_id).fields.state == "in-progress"
    assert tracker.get_item(item_id).assignee == "me"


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


# -- start ---------------------------------------------------


def _seed(project, tracker, *, state, assignee=None):
    item_id = make_work_item(project, state=state)
    if assignee is not None:
        tracker.assignees[item_id] = assignee
    return item_id


@pytest.mark.parametrize(
    ("state", "assignee"),
    [
        ("open", None),
        ("open", "me"),
        ("in-progress", "me"),
        ("open", "someone-else"),
        ("in-progress", "someone-else"),
        ("in-progress", None),
    ],
)
def test_start_goes_ahead_and_assigns_the_acting_login(project, ccpr_root, tracker, state, assignee):
    item_id = _seed(project, tracker, state=state, assignee=assignee)

    _start(project, ccpr_root, item_id)

    assert tracker.get_item(item_id).fields.state == "in-progress"
    assert tracker.get_item(item_id).assignee == "me"


def test_start_reads_the_login_before_it_writes_anything(project, ccpr_root, tracker, monkeypatch):
    item_id = make_work_item(project, state="open")
    head_before = _head(project)

    def _broken():
        raise workitems.WorkItemError("credentials file is broken")

    monkeypatch.setattr(tracker, "acting_login", _broken)

    with pytest.raises(workitems.WorkItemError):
        _start(project, ccpr_root, item_id)

    assert runs.list_open(project).runs == []
    assert _head(project) == head_before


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


def test_a_repeated_bind_after_the_claim_was_undone_assigns_the_acting_login(project, ccpr_root, tracker):
    resolution, state, item_id = _bound_run_whose_item_changed_hands(project, ccpr_root, tracker)

    _bind(resolution, project, state.run, item_id)

    assert tracker.get_item(item_id).assignee == "me"


def test_a_repeated_bind_leaves_an_in_progress_item_held_by_someone_else_alone(project, ccpr_root, tracker):
    resolution, state, item_id = _bound_run_whose_item_changed_hands(project, ccpr_root, tracker)
    tracker.update_item(item_id, state="in-progress")

    _bind(resolution, project, state.run, item_id)

    assert tracker.get_item(item_id).fields.state == "in-progress"
    assert tracker.get_item(item_id).assignee == "someone-else"
