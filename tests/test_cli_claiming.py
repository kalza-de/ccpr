"""Claiming from the CLI: the hint when the person's login is unknown and the
confirmation rule of `ccpr item set --state in-progress`. In-process against a
tracker double with assignees (see `_claiming_test_helpers`).
"""

import json

import pytest

from ccpr.commands import runs_cmd, workitem_cmd
from ccpr.engine import workitems

from _claiming_test_helpers import AssigneeProvider
from _cli_engine_test_helpers import make_project


@pytest.fixture
def project(tmp_path):
    return make_project(tmp_path)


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
    return runs_cmd.run(["start", "bugfix", "--project", str(project), *args], project / ".ccpr")


def _set(project, item_id, *args):
    return workitem_cmd.run_item(["set", item_id, "--project", str(project), *args], project / ".ccpr")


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


def test_runs_start_refusal_names_the_assignee_and_exits_four(project, tracker, capsys):
    item_id = _add_item(tracker, assignee="someone-else")

    code = _start(project, "--work-item", item_id)

    assert code == 4
    err = capsys.readouterr().err
    assert "'someone-else'" in err
    assert "--take-over" in err
    assert tracker.get_item(item_id).assignee == "someone-else"


def test_runs_start_take_over_overwrites_the_assignee(project, tracker, capsys):
    item_id = _add_item(tracker, assignee="someone-else")

    code = _start(project, "--work-item", item_id, "--take-over")

    assert code == 0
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


def test_item_set_in_progress_on_an_item_assigned_to_someone_else_needs_a_human(project, tracker, capsys):
    item_id = _add_item(tracker, assignee="someone-else")

    code = _set(project, item_id, "--state", "in-progress")

    assert code == 4
    err = capsys.readouterr().err
    assert item_id in err
    assert "'someone-else'" in err
    assert "human must confirm" in err
    assert "--take-over" in err
    assert tracker.get_item(item_id).fields.state == "open"
    assert tracker.get_item(item_id).assignee == "someone-else"


def test_item_set_in_progress_with_take_over_overwrites_the_assignee(project, tracker, capsys):
    item_id = _add_item(tracker, assignee="someone-else")

    code = _set(project, item_id, "--state", "in-progress", "--take-over")

    assert code == 0
    assert tracker.get_item(item_id).assignee == "me"


def test_item_set_in_progress_on_an_item_already_assigned_to_me_goes_ahead(project, tracker, capsys):
    item_id = _add_item(tracker, assignee="me")

    assert _set(project, item_id, "--state", "in-progress") == 0


def test_item_set_in_progress_without_a_login_treats_every_assignee_as_someone_else(project, tracker, capsys):
    tracker.login = None
    item_id = _add_item(tracker, assignee="me")

    assert _set(project, item_id, "--state", "in-progress") == 4


def test_item_set_of_other_states_and_fields_never_asks_or_assigns(project, tracker, capsys):
    item_id = _add_item(tracker, assignee="someone-else")

    assert _set(project, item_id, "--state", "done") == 0
    assert _set(project, item_id, "--title", "renamed") == 0

    assert tracker.assignee_writes == []
    assert tracker.get_item(item_id).assignee == "someone-else"


def test_item_set_take_over_json_output_stays_an_item(project, tracker, capsys):
    item_id = _add_item(tracker, assignee="someone-else")

    code = _set(project, item_id, "--state", "in-progress", "--take-over", "--json")

    assert code == 0
    assert json.loads(capsys.readouterr().out)["fields"]["state"] == "in-progress"


def test_item_set_in_progress_compares_the_assignee_ignoring_case(project, tracker, capsys):
    item_id = _add_item(tracker, assignee="ME")

    assert _set(project, item_id, "--state", "in-progress") == 0


# -- take-over without a login ------------------------------------------------


def _assert_unchanged_assignee_warning(err, assignee):
    assert "NOT changed" in err
    assert f"'{assignee}'" in err
    assert "no login is set" in err


def test_runs_start_take_over_without_a_login_warns_that_the_assignee_stays(project, tracker, capsys):
    tracker.login = None
    item_id = _add_item(tracker, assignee="someone-else")

    code = _start(project, "--work-item", item_id, "--take-over")

    assert code == 0
    _assert_unchanged_assignee_warning(capsys.readouterr().err, "someone-else")
    assert tracker.get_item(item_id).assignee == "someone-else"


def test_item_set_take_over_without_a_login_warns_that_the_assignee_stays(project, tracker, capsys):
    tracker.login = None
    item_id = _add_item(tracker, assignee="someone-else")

    code = _set(project, item_id, "--state", "in-progress", "--take-over")

    assert code == 0
    _assert_unchanged_assignee_warning(capsys.readouterr().err, "someone-else")


def test_take_over_without_a_login_on_an_unassigned_item_only_gives_the_hint(project, tracker, capsys):
    tracker.login = None
    item_id = _add_item(tracker, state="in-progress")

    assert _start(project, "--work-item", item_id, "--take-over") == 0

    err = capsys.readouterr().err
    assert "no login is set" in err
    assert "NOT changed" not in err


def test_take_over_with_a_login_gives_no_unchanged_warning(project, tracker, capsys):
    item_id = _add_item(tracker, assignee="someone-else")

    assert _start(project, "--work-item", item_id, "--take-over") == 0

    assert capsys.readouterr().err == ""


# -- runs bind -------------------------------------------------------------


def _bind(project, item_id, *args):
    started = runs_cmd.run(["start", "planning-later", "--project", str(project)], project / ".ccpr")
    assert started == 0
    return runs_cmd.run(["bind", item_id, "--project", str(project), *args], project / ".ccpr")


def test_runs_bind_on_an_item_assigned_to_someone_else_needs_a_human(project, tracker, capsys):
    item_id = tracker.create_item(title="an epic", type="epic", priority="medium").fields.id
    tracker.assignees[item_id] = "someone-else"

    code = _bind(project, item_id)

    assert code == 4
    err = capsys.readouterr().err
    assert "'someone-else'" in err
    assert "--take-over" in err
    assert tracker.get_item(item_id).assignee == "someone-else"


def test_runs_bind_with_take_over_takes_the_item_over(project, tracker, capsys):
    item_id = tracker.create_item(title="an epic", type="epic", priority="medium").fields.id
    tracker.assignees[item_id] = "someone-else"

    code = _bind(project, item_id, "--take-over")

    assert code == 0
    assert tracker.get_item(item_id).assignee == "me"


def test_runs_bind_take_over_without_a_login_warns_that_the_assignee_stays(project, tracker, capsys):
    tracker.login = None
    item_id = tracker.create_item(title="an epic", type="epic", priority="medium").fields.id
    tracker.assignees[item_id] = "someone-else"

    code = _bind(project, item_id, "--take-over")

    assert code == 0
    _assert_unchanged_assignee_warning(capsys.readouterr().err, "someone-else")


# -- item set: a failed assignment after the state changed ----------------------


def test_item_set_names_the_half_done_state_when_the_assignment_fails(project, tracker, capsys):
    tracker.rejected_logins = {"me"}
    item_id = _add_item(tracker)

    code = _set(project, item_id, "--state", "in-progress")

    assert code == 1
    err = capsys.readouterr().err
    assert "state was changed to in-progress" in err
    assert "assignee was not set" in err
    assert "rejected login 'me'" in err
    assert tracker.get_item(item_id).fields.state == "in-progress"
