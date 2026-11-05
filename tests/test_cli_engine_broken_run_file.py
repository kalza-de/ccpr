"""A run file that does not load, seen by `ccpr status` and `ccpr next` when no
other run is open: a validation error (exit 1) that names the file, the load
error and the way out, not "no open run" (exit 3). With a valid open run the
broken file does not stop the command.
"""

import json

import pytest

from _cli_engine_test_helpers import make_project, run_ccpr


def _write_run_file(project_root, name, text):
    runs_dir = project_root / ".ccpr-state" / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    (runs_dir / name).write_text(text, encoding="utf-8")


@pytest.mark.parametrize("command", [["status"], ["status", "--json"], ["next"], ["next", "--json"]])
def test_a_sole_run_file_that_does_not_load_is_a_validation_error_naming_it_and_the_way_out(tmp_path, command):
    project_root = make_project(tmp_path)
    _write_run_file(project_root, "bugfix-7b31.md", "no front matter here\n")

    result = run_ccpr(project_root, *command)

    assert result.returncode == 1, (result.stdout, result.stderr)
    assert result.stdout == ""
    lines = result.stderr.splitlines()
    assert len(lines) == 1, result.stderr
    assert lines[0].startswith(f"ccpr {command[0]}: error: run file ")
    assert "bugfix-7b31.md is invalid: " in lines[0]
    assert "`ccpr runs abandon bugfix-7b31 --reason <why>`" in lines[0]
    assert "no opening '---' frontmatter fence found" in lines[0]  # the load error itself
    assert "no open run" not in lines[0]


def test_two_run_files_that_do_not_load_are_each_named_with_their_own_hint(tmp_path):
    project_root = make_project(tmp_path)
    _write_run_file(project_root, "bugfix-7b31.md", "no front matter here\n")
    _write_run_file(project_root, "change-1a2b.md", "---\nstatus: weird\n---\n")

    result = run_ccpr(project_root, "status")

    assert result.returncode == 1, result.stderr
    assert len(result.stderr.splitlines()) == 1, result.stderr
    assert "bugfix-7b31.md is invalid: " in result.stderr
    assert "change-1a2b.md is invalid: " in result.stderr
    assert "`ccpr runs abandon bugfix-7b31 --reason <why>`" in result.stderr
    assert "`ccpr runs abandon change-1a2b --reason <why>`" in result.stderr


@pytest.mark.parametrize("command", [["status"], ["next"]])
def test_without_any_run_file_the_answer_stays_no_open_run_with_exit_3(tmp_path, command):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, *command)

    assert result.returncode == 3
    assert result.stderr.startswith(f"ccpr {command[0]}: no open run -- start one with `runs start <recipe>`")


def test_a_valid_open_run_is_used_although_a_second_run_file_does_not_load(tmp_path):
    project_root = make_project(tmp_path)
    started = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)
    _write_run_file(project_root, "broken-run.md", "no front matter here\n")

    result = run_ccpr(project_root, "status", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["run"] == started["run"]
    assert "broken-run" not in result.stderr


def _closed_run_file_that_does_not_load(project_root):
    started = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)
    run_id = started["run"]
    closed = run_ccpr(project_root, "runs", "abandon", run_id, "--reason", "done with it")
    assert closed.returncode == 0, closed.stderr
    path = project_root / ".ccpr-state" / "runs" / f"{run_id}.md"
    text = path.read_text(encoding="utf-8")
    assert "status: closed" in text
    path.write_text(text.replace("status: closed", "status: closed\nno_such_field: 1", 1), encoding="utf-8")
    return run_id, path


def test_a_closed_run_file_that_does_not_load_is_an_error_naming_it_and_abandon_deletes_it(tmp_path):
    project_root = make_project(tmp_path)
    run_id, path = _closed_run_file_that_does_not_load(project_root)

    status = run_ccpr(project_root, "status")

    assert status.returncode == 1, (status.stdout, status.stderr)
    assert status.stderr.startswith("ccpr status: error: run file ")
    assert f"{run_id}.md is invalid: " in status.stderr
    assert f"`ccpr runs abandon {run_id} --reason <why>`" in status.stderr
    abandoned = run_ccpr(project_root, "runs", "abandon", run_id, "--reason", "broken closed run")
    assert abandoned.returncode == 0, abandoned.stderr
    assert not path.exists()
