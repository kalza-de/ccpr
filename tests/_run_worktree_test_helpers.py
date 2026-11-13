"""Shared setup for the CLI tests of a recipe with `worktree: true` (not collected by pytest itself)."""

import json
import re
import shlex
import subprocess
import sys

from _cli_engine_test_helpers import DEFAULT_CONFIG, ccpr_data_dir, git, make_project, run_ccpr

RECIPE = """\
---
id: {id}
version: 1
title: In a worktree
summary: A recipe whose run builds in its own worktree.
work_item:
  mode: none
{field}phases:
  - use: retro
---
# In a worktree
"""

SETUP_OK = f'{sys.executable} -c \'open("setup-ran", "w").write("ok")\''
SETUP_FAILS = f"{sys.executable} -c 'import sys; print(\"setup-says-no\"); sys.exit(4)'"


def project(tmp_path, setup=SETUP_OK):
    config = DEFAULT_CONFIG + (f"  setup: {json.dumps(setup)}\n" if setup else "")
    root = make_project(tmp_path, config=config)
    recipes = ccpr_data_dir(root) / "recipes"
    (recipes / "in-worktree.md").write_text(RECIPE.format(id="in-worktree", field="worktree: true\n"), encoding="utf-8")
    (recipes / "plain.md").write_text(RECIPE.format(id="plain", field=""), encoding="utf-8")
    return root


def worktree_of(root, run_id):
    return root.parent / "project.worktrees" / run_id


def branches(root):
    return git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()


def run_files(root):
    runs_dir = root / ".ccpr-state" / "runs"
    return sorted(p.name for p in runs_dir.iterdir()) if runs_dir.exists() else []


def start(root, recipe="in-worktree"):
    result = run_ccpr(root, "runs", "start", recipe, "--json")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def commit_file(tree, name, text, message="add " + "a file"):
    """Write `name` in `tree` (the main checkout or a worktree) and commit it there; returns the commit."""
    path = tree / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    git(tree, "add", "--", name)
    git(tree, "commit", "-q", "-m", message)
    return git(tree, "rev-parse", "HEAD").strip()


def land(root, *args):
    return run_ccpr(root, "runs", "land", *args)


def way_out_commands(text):
    """The commands a message puts in backticks, in order."""
    return re.findall(r"`([^`]+)`", text)


def run_named(text, fragment, **placeholders):
    """Run the first command in backticks in `text` (a message) that contains `fragment`, after replacing each
    `<name>` of `placeholders`, as written; returns the finished process.
    """
    command = next(c for c in way_out_commands(text) if fragment in c)
    for name, value in placeholders.items():
        command = command.replace(f"<{name}>", value)
    return subprocess.run(shlex.split(command), capture_output=True, text=True)
