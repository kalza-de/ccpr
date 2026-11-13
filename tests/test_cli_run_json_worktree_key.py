"""`runs bind --json` and `sprint start --json` print the run like `runs` and `status` do: the
worktree path of a run that builds in one, no `worktree` key otherwise. A sprint start prints the path of the
sprint's worktree as `sprint_worktree`, and is refused for a run that builds in a worktree of its own.
"""

import json
from pathlib import Path

import pytest

from _cli_engine_test_helpers import ccpr_data_dir, make_project, run_ccpr
from _run_worktree_test_helpers import worktree_of

FIXTURE_RECIPES = ("planning-later", "sprint-loop")


def _project_with_worktree_recipes(tmp_path):
    root = make_project(tmp_path)
    recipes = ccpr_data_dir(root) / "recipes"
    for name in FIXTURE_RECIPES:
        text = (recipes / f"{name}.md").read_text(encoding="utf-8")
        text = text.replace(f"id: {name}\n", f"id: {name}-wt\n", 1).replace("phases:\n", "worktree: true\nphases:\n", 1)
        (recipes / f"{name}-wt.md").write_text(text, encoding="utf-8")
    return root


def _start(root, recipe):
    result = run_ccpr(root, "runs", "start", recipe, "--json")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["run"]


def _bind(root):
    item = run_ccpr(root, "item", "add", "--title", "an epic", "--type", "epic", "--priority", "medium", "--json")
    assert item.returncode == 0, item.stderr
    result = run_ccpr(root, "runs", "bind", json.loads(item.stdout)["fields"]["id"], "--json")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _sprint_start(root):
    result = run_ccpr(root, "sprint", "start", "--json")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize("command, recipe", [(_bind, "planning-later"), (_sprint_start, "sprint-loop")])
def test_a_run_without_the_record_prints_no_worktree_key(tmp_path, command, recipe):
    root = _project_with_worktree_recipes(tmp_path)
    _start(root, recipe)

    assert "worktree" not in command(root)


@pytest.mark.parametrize("command, recipe", [(_bind, "planning-later")])
def test_a_run_in_a_worktree_prints_the_worktree_path(tmp_path, command, recipe):
    root = _project_with_worktree_recipes(tmp_path)
    run_id = _start(root, f"{recipe}-wt")

    printed = command(root)

    assert Path(printed["worktree"]).resolve() == worktree_of(root, run_id).resolve()


WORKTREE_BASE_KEYS = ("worktree_iteration_content_base", "worktree_run_content_base")


@pytest.mark.parametrize("command, recipe", [(_bind, "planning-later")])
def test_a_run_in_a_worktree_prints_no_worktree_base_keys(tmp_path, command, recipe):
    root = _project_with_worktree_recipes(tmp_path)
    _start(root, f"{recipe}-wt")

    printed = command(root)

    assert not [key for key in WORKTREE_BASE_KEYS if key in printed]


def test_a_sprint_start_prints_the_sprint_worktree_path_and_no_base_keys_or_worktree_key(tmp_path):
    root = _project_with_worktree_recipes(tmp_path)
    run_id = _start(root, "sprint-loop")

    printed = _sprint_start(root)

    assert Path(printed["sprint_worktree"]).resolve() == worktree_of(root, run_id).resolve()
    assert "worktree" not in printed
    assert not [key for key in WORKTREE_BASE_KEYS if key in printed]


def test_a_run_that_builds_in_a_worktree_of_its_own_has_no_sprint_start(tmp_path):
    root = _project_with_worktree_recipes(tmp_path)
    _start(root, "sprint-loop-wt")

    result = run_ccpr(root, "sprint", "start")

    assert result.returncode == 1
    assert "builds in a worktree of its own" in result.stderr and "has no sprints" in result.stderr
    assert "Traceback" not in result.stderr
