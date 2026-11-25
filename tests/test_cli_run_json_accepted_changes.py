"""Every command that prints a run as JSON (`runs start`, `runs`, `runs bind`, `sprint start`) leaves
`accepted_changes` out while it is empty and shows it once a gate accepted a change; `status --json`
picks its own fields and never prints it.
"""

import json

import pytest

from ccpr.engine import runs

from _cli_engine_test_helpers import make_project, run_ccpr

ACCEPTED = {".claude/rules/constitution.md": ["0123456789abcdef0123456789abcdef01234567"]}


def _json(root, *args):
    result = run_ccpr(root, *args, "--json")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _start(root, recipe):
    return _json(root, "runs", "start", recipe)


def _list(root):
    [view] = _json(root, "runs")["open"]
    return view


def _bind(root):
    item = _json(root, "item", "add", "--title", "an epic", "--type", "epic", "--priority", "medium")
    return _json(root, "runs", "bind", item["fields"]["id"])


def _sprint_start(root):
    return _json(root, "sprint", "start")


COMMANDS = [
    pytest.param("planning-later", _list, id="runs"),
    pytest.param("planning-later", _bind, id="runs-bind"),
    pytest.param("sprint-loop", _sprint_start, id="sprint-start"),
]


def test_runs_start_prints_no_accepted_changes_for_a_new_run(tmp_path):
    root = make_project(tmp_path)

    assert "accepted_changes" not in _start(root, "planning-later")


@pytest.mark.parametrize("recipe, command", COMMANDS)
def test_a_run_without_accepted_changes_prints_no_such_key(tmp_path, recipe, command):
    root = make_project(tmp_path)
    _start(root, recipe)

    assert "accepted_changes" not in command(root)


@pytest.mark.parametrize("recipe, command", COMMANDS)
def test_a_run_with_accepted_changes_prints_them(tmp_path, recipe, command):
    root = make_project(tmp_path)
    run_id = _start(root, recipe)["run"]
    runs.update(root, run_id, "test", accepted_changes=ACCEPTED)

    assert command(root)["accepted_changes"] == ACCEPTED


def test_status_never_prints_accepted_changes(tmp_path):
    root = make_project(tmp_path)
    run_id = _start(root, "planning-later")["run"]
    runs.update(root, run_id, "test", accepted_changes=ACCEPTED)

    assert "accepted_changes" not in _json(root, "status")
