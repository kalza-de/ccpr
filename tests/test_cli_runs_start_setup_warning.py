"""`ccpr runs start` of a recipe with `worktree: true` in a project without `commands.setup`: the run starts, with a
warning that the worktree has no environment of its own and the way to set `commands.setup`."""

import json

from _cli_engine_test_helpers import run_ccpr
from _run_worktree_test_helpers import project as _project, way_out_commands, worktree_of as _wt


def _warning(path):
    return (
        f"the worktree {path} has no environment of its own: this project has no commands.setup -- if its tests need "
        "one (e.g. a virtual environment), add commands.setup with `ccpr config write`"
    )


def test_a_worktree_start_without_commands_setup_starts_and_warns_on_stderr(tmp_path):
    root = _project(tmp_path, setup=None)

    result = run_ccpr(root, "runs", "start", "in-worktree")

    assert result.returncode == 0, result.stderr
    run_id = result.stdout.split()[1]
    assert f"worktree: {_wt(root, run_id).resolve()}" in result.stdout
    assert result.stderr.splitlines() == [f"ccpr runs start: warning: {_warning(_wt(root, run_id).resolve())}"]
    assert _wt(root, run_id).is_dir()


def test_json_carries_the_warning_in_a_field_and_prints_nothing_on_stderr(tmp_path):
    root = _project(tmp_path, setup=None)

    result = run_ccpr(root, "runs", "start", "in-worktree", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["warning"] == _warning(payload["worktree"])
    assert result.stderr == ""


def test_with_commands_setup_there_is_no_warning_in_text_or_json(tmp_path):
    root = _project(tmp_path)

    plain = run_ccpr(root, "runs", "start", "in-worktree")
    as_json = run_ccpr(root, "runs", "start", "in-worktree", "--json")

    assert plain.returncode == 0 and as_json.returncode == 0
    assert "warning" not in plain.stderr
    assert "warning" not in json.loads(as_json.stdout)


def test_a_recipe_without_a_worktree_has_no_warning_in_text_or_json(tmp_path):
    root = _project(tmp_path, setup=None)

    plain = run_ccpr(root, "runs", "start", "plain")
    as_json = run_ccpr(root, "runs", "start", "plain", "--json")

    assert plain.returncode == 0 and as_json.returncode == 0
    assert "warning" not in plain.stderr
    assert "warning" not in json.loads(as_json.stdout)


def test_the_way_out_of_the_warning_works_through_the_cli_from_the_message_text(tmp_path):
    root = _project(tmp_path, setup=None)
    first = run_ccpr(root, "runs", "start", "in-worktree")
    answers = tmp_path / "answers.yml"
    answers.write_text(
        'work_items:\n  provider: files\ncompanion_level: step\ncommands:\n  tests: "true"\n  setup: "true"\n',
        encoding="utf-8",
    )
    command = next(c for c in way_out_commands(first.stderr) if "config write" in c)
    assert command == "ccpr config write"

    written = run_ccpr(root, *command.split()[1:], "--answers", str(answers))
    second = run_ccpr(root, "runs", "start", "in-worktree")

    assert written.returncode == 0, written.stderr
    assert second.returncode == 0, second.stderr
    assert "warning" not in second.stderr
