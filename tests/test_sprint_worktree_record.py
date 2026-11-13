"""The run-file record of a sprint built in its own worktree (`sprint_worktree`): left out of the file while it has
its default value, loaded back when set, and shown by every command that prints a run.
"""

import json

import pytest

from ccpr.commands import render
from ccpr.engine import runs, worktrees

from _engine_test_helpers import commit_all, init_repo, make_resolution


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


def _run_file(project, run_id):
    return (project / ".ccpr-state" / "runs" / f"{run_id}.md").read_text(encoding="utf-8")


def _started(project):
    return runs.start(make_resolution("change", ["build"]), "change", project)


def test_the_record_is_false_by_default_and_left_out_of_the_run_file(project):
    state = _started(project)

    assert state.sprint_worktree is False
    assert "sprint_worktree" not in _run_file(project, state.run)


def test_a_set_record_is_written_and_loaded_back(project):
    state = _started(project)

    runs.update(project, state.run, "test", sprint_worktree=True)

    assert "sprint_worktree: true" in _run_file(project, state.run)
    assert runs.load_run(project, state.run).sprint_worktree is True


def test_the_record_goes_out_of_the_run_file_again_when_it_is_reset(project):
    state = _started(project)
    runs.update(project, state.run, "test", sprint_worktree=True)

    runs.update(project, state.run, "test", sprint_worktree=False)

    assert "sprint_worktree" not in _run_file(project, state.run)


def test_run_view_names_the_path_of_the_sprint_worktree_of_a_run_that_has_one(project):
    state = _started(project)
    state = runs.update(project, state.run, "test", sprint_worktree=True)

    view = render.run_view(state, project)

    assert view["sprint_worktree"] == str(worktrees.run_worktree_path(project, state.run))


def test_run_view_has_no_sprint_worktree_key_for_a_run_without_one(project):
    view = render.run_view(_started(project), project)

    assert "sprint_worktree" not in view
    assert json.dumps(view)


def _status_of_a_run_with_the_record(tmp_path, *args):
    from _cli_engine_test_helpers import make_project, run_ccpr

    root = make_project(tmp_path)
    started = run_ccpr(root, "runs", "start", "bugfix", "--json")
    run_id = json.loads(started.stdout)["run"]
    runs.update(root, run_id, "test", sprint_worktree=True)
    return root, run_id, run_ccpr(root, "status", *args)


def test_status_json_names_the_sprint_worktree_of_a_run_that_has_one(tmp_path):
    root, run_id, result = _status_of_a_run_with_the_record(tmp_path, "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["sprint_worktree"] == str(worktrees.run_worktree_path(root, run_id))


def test_status_json_has_no_sprint_worktree_key_without_the_record(tmp_path):
    from _cli_engine_test_helpers import make_project, run_ccpr

    root = make_project(tmp_path)
    run_ccpr(root, "runs", "start", "bugfix")

    assert "sprint_worktree" not in json.loads(run_ccpr(root, "status", "--json").stdout)


def test_status_text_names_the_sprint_worktree_of_a_run_that_has_one(tmp_path):
    root, run_id, result = _status_of_a_run_with_the_record(tmp_path)

    assert f"sprint worktree: {worktrees.run_worktree_path(root, run_id)}" in result.stdout


def test_runs_json_names_the_sprint_worktree_of_a_run_whose_sprint_is_in_one(tmp_path):
    from _sprint_worktree_test_helpers import started_sprint
    from _cli_engine_test_helpers import run_ccpr

    root, run_id, wt = started_sprint(tmp_path)

    [listed] = json.loads(run_ccpr(root, "runs", "--json").stdout)["open"]

    assert listed["run"] == run_id and listed["sprint_worktree"] == str(wt.resolve())
    assert "worktree" not in listed


def test_runs_json_has_no_sprint_worktree_key_for_a_run_without_a_started_sprint(tmp_path):
    from _cli_engine_test_helpers import make_project, run_ccpr

    root = make_project(tmp_path)
    run_ccpr(root, "runs", "start", "sprint-loop")

    [listed] = json.loads(run_ccpr(root, "runs", "--json").stdout)["open"]

    assert "sprint_worktree" not in listed
