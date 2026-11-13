"""Shared setup for the tests of a sprint in its own worktree (not collected by pytest itself)."""

import json

from _cli_engine_test_helpers import DEFAULT_CONFIG, git, make_project, run_ccpr

KEYED_CONFIG = DEFAULT_CONFIG + "project:\n  type: cli\n  git_host: unknown\n  key: APP\n"
SPRINT_BRANCH = "sprint/APP-Sprint-1"


def sprint_config(setup=None):
    if setup is None:
        return KEYED_CONFIG
    return KEYED_CONFIG.replace('  tests: "true"\n', f'  tests: "true"\n  setup: {json.dumps(setup)}\n')


def started_sprint(tmp_path, *, setup=None, recipe="sprint-loop"):
    """`(project root, run id, sprint worktree)` of a run of `recipe` whose sprint `APP Sprint 1` was started."""
    root = make_project(tmp_path, config=sprint_config(setup))
    (root / ".gitignore").write_text(".ccpr-state/workitems.lock\n")  # what `ccpr init` does
    git(root, "add", "--", ".gitignore")
    git(root, "commit", "-q", "-m", "ignore the work item lock")
    run_id = json.loads(_ok(run_ccpr(root, "runs", "start", recipe, "--json")).stdout)["run"]
    started = json.loads(_ok(run_ccpr(root, "sprint", "start", "--json")).stdout)
    assert "sprint_worktree" in started
    return root, run_id, root.parent / "project.worktrees" / run_id


def _ok(result):
    assert result.returncode == 0, result.stderr
    return result


def commit_file(tree, name, text, message="add a file"):
    """Write `name` in `tree` (the main checkout or a worktree) and commit it there; returns the commit."""
    path = tree / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    git(tree, "add", "--", name)
    git(tree, "commit", "-q", "-m", message)
    return git(tree, "rev-parse", "HEAD").strip()
