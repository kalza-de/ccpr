"""`runs bind --json` and `sprint start --json` print the run like `runs` and `status` do: the
worktree path of a run that builds in one, no `worktree` key otherwise.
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


@pytest.mark.parametrize("command, recipe", [(_bind, "planning-later"), (_sprint_start, "sprint-loop")])
def test_a_run_in_a_worktree_prints_the_worktree_path(tmp_path, command, recipe):
    root = _project_with_worktree_recipes(tmp_path)
    run_id = _start(root, f"{recipe}-wt")

    printed = command(root)

    assert Path(printed["worktree"]).resolve() == worktree_of(root, run_id).resolve()


WORKTREE_BASE_KEYS = ("worktree_iteration_content_base", "worktree_run_content_base")


@pytest.mark.parametrize("command, recipe", [(_bind, "planning-later"), (_sprint_start, "sprint-loop")])
def test_a_run_in_a_worktree_prints_no_worktree_base_keys(tmp_path, command, recipe):
    root = _project_with_worktree_recipes(tmp_path)
    _start(root, f"{recipe}-wt")

    printed = command(root)

    assert not [key for key in WORKTREE_BASE_KEYS if key in printed]
