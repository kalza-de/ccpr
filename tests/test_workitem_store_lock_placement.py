"""Pins where the work-item store lock lives and what that means for git.

`.ccpr-state/workitems.lock` stays inside the (per-worktree) state directory:
`ccpr init` commits a `.gitignore` there that hides `*.lock`, so using the
store never dirties the tree, and each linked worktree has its own lock, so
worktrees do not wait for one another while writers in one worktree do.
"""

import subprocess

import pytest

from _cli_engine_test_helpers import DEFAULT_CONFIG, REPO_ROOT, ccpr_argv, ccpr_env, commit_all, git, init_repo
from ccpr.engine import filelock
from ccpr.engine.workitems import WorkItemError
from ccpr.engine.workitems.files import FilesWorkItemProvider

CCPR_ENV = ccpr_env(REPO_ROOT / "src")


def run_ccpr(*args):
    return subprocess.run(ccpr_argv(*args), capture_output=True, text=True, env=CCPR_ENV)


@pytest.fixture
def project(tmp_path):
    """A git project set up by `ccpr init` with a files-provider config, all committed."""
    root = init_repo(tmp_path / "project")
    (root / "ccpr.config.yml").write_text(DEFAULT_CONFIG, encoding="utf-8")
    init = run_ccpr("init", "--project", str(root), "--non-interactive")
    assert init.returncode == 0, init.stderr
    commit_all(root, "project set up")
    return root


def test_using_the_work_item_store_leaves_git_status_clean(project):
    added = run_ccpr("item", "add", "--project", str(project), "--title", "T", "--type", "task", "--priority", "low")

    assert added.returncode == 0, added.stderr
    assert (project / ".ccpr-state" / "workitems.lock").is_file()
    assert git(project, "status", "--porcelain") == ""


def test_two_linked_worktrees_hold_their_store_locks_at_the_same_time(project, tmp_path, monkeypatch):
    monkeypatch.setattr(filelock, "DEFAULT_TIMEOUT", 0.3)
    worktrees = []
    for name in ("one", "two"):
        path = tmp_path / name
        git(project, "worktree", "add", "-q", "-b", name, str(path))
        worktrees.append(path)

    with FilesWorkItemProvider(worktrees[0])._locked():
        with FilesWorkItemProvider(worktrees[1])._locked():
            for worktree in worktrees:
                assert (worktree / ".ccpr-state" / "workitems.lock").is_file()
                assert git(worktree, "status", "--porcelain") == ""


def test_two_writers_in_one_worktree_serialise(project, monkeypatch):
    monkeypatch.setattr(filelock, "DEFAULT_TIMEOUT", 0.3)

    with FilesWorkItemProvider(project)._locked():
        with pytest.raises(WorkItemError, match="could not acquire the lock"):
            with FilesWorkItemProvider(project)._locked():
                pass
