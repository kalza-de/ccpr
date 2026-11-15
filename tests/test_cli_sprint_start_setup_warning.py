"""`ccpr sprint start` in a project without `commands.setup`: the sprint starts, with the warning of `runs start` for
the sprint worktree; with `commands.setup` there is none."""

import json

from _cli_engine_test_helpers import make_project, run_ccpr
from _engine_test_helpers import FILES_WORK_ITEMS_CONFIG
from _legacy_sprint import start_legacy_sprint
from _sprint_worktree_test_helpers import sprint_config


def _warning(path):
    return (
        f"the worktree {path} has no environment of its own: this project has no commands.setup -- if its tests need "
        "one (e.g. a virtual environment), add commands.setup with `ccpr config write`"
    )


def _project_with_run(tmp_path, setup):
    root = make_project(tmp_path, config=sprint_config(setup))
    run_ccpr(root, "runs", "start", "sprint-loop")
    return root


def _sprint_worktree(root, text):
    return (root.parent / "project.worktrees" / text.split("(run ")[1].split(",")[0]).resolve()


def test_a_sprint_start_without_commands_setup_warns_on_stderr_naming_the_sprint_worktree(tmp_path):
    root = _project_with_run(tmp_path, None)

    result = run_ccpr(root, "sprint", "start")

    assert result.returncode == 0, result.stderr
    path = _sprint_worktree(root, result.stdout)
    assert f"worktree: {path}" in result.stdout
    assert result.stderr.splitlines() == [f"ccpr sprint start: warning: {_warning(path)}"]


def test_json_carries_the_warning_in_a_field_and_prints_nothing_on_stderr(tmp_path):
    root = _project_with_run(tmp_path, None)

    result = run_ccpr(root, "sprint", "start", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["warning"] == _warning(payload["sprint_worktree"])
    assert result.stderr == ""


def test_with_commands_setup_there_is_no_warning_in_text_or_json(tmp_path):
    root = _project_with_run(tmp_path, "true")

    plain = run_ccpr(root, "sprint", "start")
    as_json = run_ccpr(root, "sprint", "start", "--json")

    assert plain.returncode == 0 and as_json.returncode == 0
    assert "warning" not in plain.stderr
    assert "warning" not in json.loads(as_json.stdout)


def test_an_old_layout_sprint_has_no_worktree_and_so_no_warning_in_text_or_json(tmp_path):
    root = make_project(tmp_path, config=sprint_config(None))
    run_id = json.loads(run_ccpr(root, "runs", "start", "sprint-loop", "--json").stdout)["run"]
    start_legacy_sprint(None, root, run_id, work_items_config=FILES_WORK_ITEMS_CONFIG, project_key="APP")

    plain = run_ccpr(root, "sprint", "start")
    as_json = run_ccpr(root, "sprint", "start", "--json")

    assert plain.returncode == 0, plain.stderr
    assert as_json.returncode == 0, as_json.stderr
    assert plain.stderr == ""
    assert "warning" not in json.loads(as_json.stdout)
