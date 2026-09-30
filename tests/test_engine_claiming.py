"""Claiming a work item: the run's state mirror also sets and releases the
assignee (see docs/adr/0002-work-items-and-conditional-gate-passes.md).

The tracker is an in-memory stand-in on top of the `files` provider, which
has no assignees of its own.
"""

import dataclasses

import pytest

from ccpr.engine import runs, workitems
from ccpr.engine.workitems.files import FilesWorkItemProvider

from _engine_test_helpers import (
    FILES_WORK_ITEMS_CONFIG,
    commit_all,
    init_repo,
    make_resolution,
    make_work_item,
)


class AssigneeProvider(FilesWorkItemProvider):
    """A files provider with an in-memory assignee per item and a known acting login."""

    def __init__(self, project_root, login="me"):
        super().__init__(project_root)
        self.login = login
        self.assignees = {}
        self.assignee_writes = []
        self.rejected_logins = set()

    def acting_login(self):
        return self.login

    def missing_login_hint(self):
        return None if self.login else "no login is set -- add one"

    def set_assignee(self, item_id, login):
        self.assignee_writes.append((item_id, login))
        if login in self.rejected_logins:
            raise workitems.WorkItemError(f"tracker rejected login {login!r}")
        if login is None:
            self.assignees.pop(item_id, None)
        else:
            self.assignees[item_id] = login

    def get_item(self, item_id):
        item = super().get_item(item_id)
        return dataclasses.replace(item, assignee=self.assignees.get(item_id))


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


def test_an_aborted_run_leaves_an_assignee_who_is_someone_else(project, ccpr_root, tracker):
    item_id = make_work_item(project, state="open")
    state = _start(project, ccpr_root, item_id)
    tracker.assignees[item_id] = "someone-else"

    _close(project, state.run, "open")

    assert tracker.get_item(item_id).fields.state == "open"
    assert tracker.get_item(item_id).assignee == "someone-else"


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

    _close(project, state.run, "open")

    assert tracker.assignee_writes == []


# -- bind ----------------------------------------------------------------


def _bind_to(project, ccpr_root, item_id):
    resolution = make_resolution("planning", ["p0", "p1"], work_item_mode="later")
    state = runs.start(resolution, "planning", project, ccpr_root)
    runs.bind_work_item(resolution, project, state.run, item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    return state


def test_bind_assigns_an_unassigned_item_to_the_acting_login(project, ccpr_root, tracker):
    item_id = make_work_item(project, type="epic", state="open")

    _bind_to(project, ccpr_root, item_id)

    assert tracker.get_item(item_id).assignee == "me"


def test_bind_never_overwrites_an_assignee_who_is_someone_else(project, ccpr_root, tracker):
    item_id = make_work_item(project, type="epic", state="open")
    tracker.assignees[item_id] = "someone-else"

    _bind_to(project, ccpr_root, item_id)

    assert tracker.get_item(item_id).fields.state == "in-progress"
    assert tracker.get_item(item_id).assignee == "someone-else"
