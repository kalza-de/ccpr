"""The handbook explains the project root from a worktree by the git common dir, and ADR 0009 lists package data as it is."""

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
HANDBOOK = REPO_ROOT / "docs" / "handbook"
ADR_0009 = REPO_ROOT / "docs" / "adr" / "0009-installation-as-a-python-package.md"


def _flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def test_the_handbook_does_not_mention_a_wrapper():
    for name in ("commands.md", "storage.md"):
        assert "wrapper" not in _flat(HANDBOOK / name), name


def test_commands_handbook_says_a_bare_ccpr_or_project_worktree_acts_on_the_main_checkout():
    assert (
        "A bare `ccpr` in an item or run worktree, or with `--project <worktree>`, acts on the main checkout "
        "(the project root is the parent of the git common dir)" in _flat(HANDBOOK / "commands.md")
    )


def test_commands_handbook_says_the_refusal_comes_only_from_an_item_run_or_sprint_branch_in_the_main_checkout():
    text = _flat(HANDBOOK / "commands.md")

    assert (
        "and is refused only when the main checkout itself has an `item/<id>`, `run/<run id>` or `sprint/<name>` "
        "branch checked out." in text
    )
    assert "only `--project <worktree>` hits the refusal" not in text


def test_storage_handbook_says_a_bare_ccpr_takes_the_parent_of_the_git_common_dir_as_the_root():
    assert (
        "In a session, a bare `ccpr` takes the parent of the git common dir as the project root, "
        "so it acts on the main checkout even when the shell is inside a worktree or `--project <worktree>` is given."
        in _flat(HANDBOOK / "storage.md")
    )


def test_storage_handbook_says_a_writing_command_refuses_while_an_item_branch_is_checked_out_in_the_main_checkout():
    text = _flat(HANDBOOK / "storage.md")

    assert "A writing command refuses while an `item/*` branch is checked out in that main checkout." in text
    assert "points it elsewhere" not in text


def _run(project_root, *args):
    base = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/nonexistent")}
    env = ccpr_env(copy_src_root(project_root), base)
    return subprocess.run(ccpr_argv(*args), capture_output=True, text=True, env=env)


def test_project_worktree_acts_on_the_main_checkout_and_is_not_refused(tmp_path):
    project_root = make_project(tmp_path)
    worktree = tmp_path / "project.worktrees" / "x"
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


def test_adr_0009_lists_the_data_directories_the_package_ships():
    text = _flat(ADR_0009)

    assert "(agents, recipes, phases, regulatory packs, orchestrator brief, hook registry)" in text
    shipped = {p.name for p in data_root().iterdir() if p.is_dir()}
    assert {"agents", "recipes", "phases", "regulatory", "orchestrator", "hooks"} <= shipped
    assert "schemas" not in shipped


def test_adr_0009_says_the_json_schemas_are_generated_to_the_repo_root_and_are_not_package_data():
    assert (
        "The JSON Schemas are generated to the repo-root `schemas/` by `python -m ccpr.schema --write` and are not package data"
        in _flat(ADR_0009)
    )
    assert schema_main.DEFAULT_OUT_DIR == REPO_ROOT / "schemas"
