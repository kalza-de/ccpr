"""Assigning from the CLI: the hint when the person's login is unknown and the
assignment of `ccpr item set --state in-progress`. In-process against a
tracker double with assignees (see `_claiming_test_helpers`).
"""

import pytest

from ccpr.commands import runs_cmd, workitem_cmd
from ccpr.engine import workitems

from _claiming_test_helpers import AssigneeProvider
from _cli_engine_test_helpers import DEFAULT_CONFIG, make_project


@pytest.fixture
def project(tmp_path):
    # `bugfix` builds in a worktree; `commands.setup` keeps `runs start` from warning about its environment
    return make_project(tmp_path, config=DEFAULT_CONFIG + '  setup: "true"\n')


@pytest.fixture
def tracker(project, monkeypatch):
    provider = AssigneeProvider(project)
    monkeypatch.setattr(workitems, "get_provider", lambda project_root, config, **_: provider)
    return provider


def _add_item(tracker, *, state="open", assignee=None):
    item = tracker.create_item(title="an item", type="bug", priority="medium", state=state)
    if assignee is not None:
        tracker.assignees[item.fields.id] = assignee
    return item.fields.id


def _start(project, *args):
    return runs_cmd.run(["start", "bugfix", "--project", str(project), *args])


def _set(project, item_id, *args):
    return workitem_cmd.run_item(["set", item_id, "--project", str(project), *args])


# -- runs start -------------------------------------------------------------


def test_runs_start_hints_once_how_to_add_the_login_when_it_is_unknown(project, tracker, capsys):
    tracker.login = None
    item_id = _add_item(tracker)

    code = _start(project, "--work-item", item_id)

    assert code == 0
    err = capsys.readouterr().err
    assert err.count("no login is set") == 1


def test_runs_start_stays_quiet_about_the_login_when_it_is_known(project, tracker, capsys):
    item_id = _add_item(tracker)

    code = _start(project, "--work-item", item_id)

    assert code == 0
    assert capsys.readouterr().err == ""
    assert tracker.get_item(item_id).assignee == "me"


# -- item set ---------------------------------------------------------------


def test_item_set_in_progress_assigns_the_acting_login(project, tracker, capsys):
    item_id = _add_item(tracker)

    code = _set(project, item_id, "--state", "in-progress")

    assert code == 0
    assert tracker.get_item(item_id).fields.state == "in-progress"
    assert tracker.get_item(item_id).assignee == "me"


def test_item_set_in_progress_hints_once_how_to_add_the_login_when_it_is_unknown(project, tracker, capsys):
    tracker.login = None
    item_id = _add_item(tracker)

    code = _set(project, item_id, "--state", "in-progress")

    assert code == 0
    assert capsys.readouterr().err.count("no login is set") == 1
    assert tracker.assignee_writes == []


def test_item_set_in_progress_on_an_item_assigned_to_someone_else_assigns_the_acting_login(project, tracker, capsys):
    item_id = _add_item(tracker, assignee="someone-else")

    code = _set(project, item_id, "--state", "in-progress")

    assert code == 0
    assert tracker.get_item(item_id).fields.state == "in-progress"
    assert tracker.get_item(item_id).assignee == "me"


def test_item_set_of_other_states_and_fields_never_assigns(project, tracker, capsys):
    item_id = _add_item(tracker, assignee="someone-else")

    assert _set(project, item_id, "--state", "done") == 0
    assert _set(project, item_id, "--title", "renamed") == 0

    assert tracker.assignee_writes == []
    assert tracker.get_item(item_id).assignee == "someone-else"


# -- item set: a failed assignment after the state changed ----------------------


def test_item_set_names_the_half_done_state_when_the_assignment_fails(project, tracker, capsys):
    tracker.rejected_logins = {"me"}
    item_id = _add_item(tracker)

    code = _set(project, item_id, "--state", "in-progress")

    assert code == 1
    err = capsys.readouterr().err
    assert "is in-progress but the assignee was not set" in err
    assert "rejected login 'me'" in err
    assert tracker.get_item(item_id).fields.state == "in-progress"
