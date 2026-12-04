"""A bare ccpr in a project worktree acts on the main checkout; the package ships its data directories and not the schemas."""

import json
import os
import subprocess
from pathlib import Path

from ccpr.schema import __main__ as schema_main
from ccpr.paths import data_root

from _cli_engine_test_helpers import ccpr_argv, ccpr_env, copy_src_root, git, make_project

REPO_ROOT = Path(__file__).resolve().parent.parent
_ENTRY = """\
---
timestamp: "2026-01-01T00:00:00+00:00"
source:
  agent: dev
kind: bug
severity: low
location: some/file.py:10
summary: a small finding outside the assignment
---
Details go here.
"""


def _run(project_root, *args):
    base = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/nonexistent")}
    env = ccpr_env(copy_src_root(project_root), base)
    return subprocess.run(ccpr_argv(*args), capture_output=True, text=True, env=env)


def test_project_worktree_acts_on_the_main_checkout_and_is_not_refused(tmp_path):
    project_root = make_project(tmp_path)
    worktree = project_root / ".ccpr-worktrees" / "x"
    git(project_root, "worktree", "add", "-q", str(worktree), "-b", "item/x")
    incoming = project_root / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True)
    (incoming / "real.md").write_text(_ENTRY, encoding="utf-8")

    result = _run(project_root, "inbox", "ingest", "--json", "--project", str(worktree))

    assert result.returncode == 0, result.stderr
    assert len(json.loads(result.stdout)["created"]) == 1
    assert not (worktree / ".ccpr-state" / "inbox" / "entries").exists()


def test_a_writing_command_is_refused_when_the_main_checkout_has_an_item_branch_checked_out(tmp_path):
    project_root = make_project(tmp_path)
    git(project_root, "checkout", "-q", "-b", "item/y")

    result = _run(project_root, "inbox", "ingest", "--project", str(project_root))

    assert result.returncode == 1
    assert "the main checkout" in result.stderr
    assert "item/y checked out" in result.stderr


def test_the_package_ships_its_data_directories_and_not_the_schemas():
    shipped = {p.name for p in data_root().iterdir() if p.is_dir()}
    assert {"agents", "recipes", "phases", "regulatory", "orchestrator", "hooks"} <= shipped
    assert "schemas" not in shipped


def test_the_json_schemas_are_generated_to_the_repo_root():
    assert schema_main.DEFAULT_OUT_DIR == REPO_ROOT / "schemas"
