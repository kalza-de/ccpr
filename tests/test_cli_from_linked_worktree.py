"""A bare `ccpr` started inside a real linked worktree acts on the main
checkout: the project root is the parent of the git common dir, whatever the
working directory is.

The subprocess environment is built explicitly (only `PATH`, `HOME` and the
`PYTHONPATH` of the ccpr copy), so no inherited `CLAUDE_PROJECT_DIR` decides a
result.
"""

import json
import os
import subprocess

from _cli_engine_test_helpers import ccpr_argv, ccpr_env, copy_src_root, git, make_project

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


def _incoming(checkout):
    return checkout / ".ccpr-state" / "inbox" / "incoming"


def _linked_worktree(tmp_path, project_root):
    """`<project>/.ccpr-worktrees/x` on branch `item/x`, and a subdirectory in it."""
    worktree = project_root / ".ccpr-worktrees" / "x"
    git(project_root, "worktree", "add", "-q", str(worktree), "-b", "item/x")
    subdirectory = worktree / "deep" / "er"
    subdirectory.mkdir(parents=True)
    return worktree, subdirectory


def _run_in(cwd, project_root, *args):
    base = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/nonexistent")}
    env = ccpr_env(copy_src_root(project_root), base)
    assert "CLAUDE_PROJECT_DIR" not in env
    return subprocess.run(ccpr_argv(*args), capture_output=True, text=True, cwd=str(cwd), env=env)


def _subjects(root, rev_range):
    return git(root, "log", "--format=%s", rev_range).splitlines()


def test_a_writing_command_from_a_worktree_subdirectory_ingests_in_the_main_checkout_only(tmp_path):
    project_root = make_project(tmp_path)
    worktree, subdirectory = _linked_worktree(tmp_path, project_root)
    decoy = _incoming(worktree) / "decoy.md"
    decoy.parent.mkdir(parents=True)
    decoy.write_text(_ENTRY, encoding="utf-8")
    real = _incoming(project_root) / "real.md"
    real.parent.mkdir(parents=True)
    real.write_text(_ENTRY, encoding="utf-8")
    main_head = git(project_root, "rev-parse", "HEAD").strip()
    main_branch = git(project_root, "branch", "--show-current").strip()

    result = _run_in(subdirectory, project_root, "inbox", "ingest", "--json")

    assert result.returncode == 0, result.stderr
    assert len(json.loads(result.stdout)["created"]) == 1
    assert not real.exists()
    assert list((project_root / ".ccpr-state" / "inbox" / "entries").iterdir())
    assert _subjects(project_root, main_head + "..HEAD")[0].startswith("chore(ccpr)")
    assert git(project_root, "rev-list", "--count", f"{main_branch}..item/x").strip() == "0"
    assert decoy.read_text(encoding="utf-8") == _ENTRY
    assert not (worktree / ".ccpr-state" / "inbox" / "entries").exists()


def test_a_read_only_command_from_a_worktree_subdirectory_reads_the_main_checkout(tmp_path):
    project_root = make_project(tmp_path)
    worktree, subdirectory = _linked_worktree(tmp_path, project_root)
    (_incoming(project_root)).mkdir(parents=True)
    (_incoming(project_root) / "real.md").write_text(_ENTRY, encoding="utf-8")

    result = _run_in(subdirectory, project_root, "inbox", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["counts"]["incoming"] == 1
