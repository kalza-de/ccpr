"""`command_passes` (the command criteria that passed on a tree) stays out of the run file and of every
command that prints a run as JSON while it is empty, and shows once a gate recorded a pass; `status --json`
picks its own fields and never prints it.
"""

import json

import pytest
from _cli_engine_test_helpers import make_project, run_ccpr

from ccpr.engine import runs
from ccpr.schema.run import CommandPass

PASSES = {"tests": CommandPass(command="true", tree="a" * 40, commit="b" * 40, phase="build", attempt=1)}
PASSES_JSON = {"tests": {"command": "true", "tree": "a" * 40, "commit": "b" * 40, "phase": "build", "attempt": 1}}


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


def test_runs_start_prints_no_command_passes_for_a_new_run(tmp_path):
    root = make_project(tmp_path)

    assert "command_passes" not in _start(root, "planning-later")


@pytest.mark.parametrize("recipe, command", COMMANDS)
def test_a_run_without_command_passes_prints_no_such_key(tmp_path, recipe, command):
    root = make_project(tmp_path)
    _start(root, recipe)

    assert "command_passes" not in command(root)


@pytest.mark.parametrize("recipe, command", COMMANDS)
def test_a_run_with_command_passes_prints_them(tmp_path, recipe, command):
    root = make_project(tmp_path)
    run_id = _start(root, recipe)["run"]
    runs.update(root, run_id, "test", command_passes=PASSES)

    assert command(root)["command_passes"] == PASSES_JSON


def test_status_never_prints_command_passes(tmp_path):
    root = make_project(tmp_path)
    run_id = _start(root, "planning-later")["run"]
    runs.update(root, run_id, "test", command_passes=PASSES)

    assert "command_passes" not in _json(root, "status")


def test_run_file_leaves_command_passes_out_while_empty(tmp_path):
    root = make_project(tmp_path)
    run_id = _start(root, "planning-later")["run"]

    assert "command_passes" not in (root / ".ccpr-state" / "runs" / f"{run_id}.md").read_text(encoding="utf-8")


def test_run_file_keeps_recorded_command_passes_and_loads_them_again(tmp_path):
    root = make_project(tmp_path)
    run_id = _start(root, "planning-later")["run"]
    runs.update(root, run_id, "test", command_passes=PASSES)

    assert "command_passes:" in (root / ".ccpr-state" / "runs" / f"{run_id}.md").read_text(encoding="utf-8")
    assert runs.load_run(root, run_id).command_passes == PASSES
