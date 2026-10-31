"""gitops edge cases found in the IC-122 holistic review."""

import subprocess

import pytest

from ccpr.engine import gitops

from _engine_test_helpers import commit_all, git, init_repo


@pytest.fixture
def repo(tmp_path):
    root = init_repo(tmp_path / "repo")
    (root / "a.txt").write_text("a\n")
    commit_all(root, "base")
    return root


def test_a_failed_cleanup_after_a_failed_commit_names_the_reset_the_human_runs(repo, monkeypatch):
    (repo / "a.txt").write_text("b\n")
    real_stage = gitops._stage_existing

    def _stage_then_lock_the_index(repo_root, paths):
        real_stage(repo_root, paths)
        (repo / ".git" / "index.lock").write_text("")  # a concurrent git now holds the index

    monkeypatch.setattr(gitops, "_stage_existing", _stage_then_lock_the_index)

    with pytest.raises(gitops.GitCleanupError) as excinfo:
        gitops.commit_only(repo, "a.txt", "msg")

    message = str(excinfo.value)
    assert "git reset -- a.txt" in message and "`! " in message
    assert excinfo.value.__cause__ is not None  # the commit's own error
    assert "git index is locked:" in message  # the lock keeps its own message
    assert "repeat the commit in a terminal" not in message


def test_unresolved_conflicts_without_an_operation_marker_refuse_writes_and_name_the_paths(repo):
    git(repo, "checkout", "-q", "-b", "other")
    (repo / "a.txt").write_text("other\n")
    git(repo, "commit", "-q", "-am", "other")
    git(repo, "checkout", "-q", "-")
    (repo / "a.txt").write_text("mine\n")
    git(repo, "commit", "-q", "-am", "mine")
    # an unmerged index entry with no MERGE_HEAD, as `git stash pop` leaves it
    subprocess.run(["git", "-C", str(repo), "merge", "other"], capture_output=True)
    (repo / ".git" / "MERGE_HEAD").unlink()
    (repo / ".git" / "MERGE_MODE").unlink(missing_ok=True)

    with pytest.raises(gitops.GitError) as excinfo:
        gitops.ensure_git_idle(repo)

    assert "a.txt" in str(excinfo.value) and "resolve" in str(excinfo.value)


def test_uncommitted_paths_leaves_out_conflicted_paths(repo):
    git(repo, "checkout", "-q", "-b", "other")
    (repo / "a.txt").write_text("other\n")
    git(repo, "commit", "-q", "-am", "other")
    git(repo, "checkout", "-q", "-")
    (repo / "a.txt").write_text("mine\n")
    git(repo, "commit", "-q", "-am", "mine")
    subprocess.run(["git", "-C", str(repo), "merge", "other"], capture_output=True)

    assert gitops.uncommitted_paths(repo, ["a.txt"]) == []


def test_commit_changes_that_fails_carries_the_paths_it_tried_to_commit(repo):
    (repo / "a.txt").write_text("b\n")
    hooks = repo / ".git" / "hooks"
    git(repo, "config", "core.hooksPath", str(hooks))
    (hooks / "pre-commit").write_text("#!/bin/sh\nexit 1\n")
    (hooks / "pre-commit").chmod(0o755)

    with pytest.raises(gitops.CommitFailedError) as excinfo:
        gitops.commit_changes(repo, ["a.txt"], "msg")

    assert excinfo.value.paths == ["a.txt"]


def test_an_interrupt_whose_cleanup_also_fails_stays_the_interrupt(repo, monkeypatch, capsys):
    (repo / "a.txt").write_text("b\n")
    real_stage = gitops._stage_existing
    real_run_literal = gitops.run_literal

    def _stage_then_lock_the_index(repo_root, paths):
        real_stage(repo_root, paths)
        (repo / ".git" / "index.lock").write_text("")

    def _interrupt_the_commit(repo_root, args):
        if args[0] == "commit":
            raise KeyboardInterrupt
        return real_run_literal(repo_root, args)

    monkeypatch.setattr(gitops, "_stage_existing", _stage_then_lock_the_index)
    monkeypatch.setattr(gitops, "run_literal", _interrupt_the_commit)

    with pytest.raises(KeyboardInterrupt):
        gitops.commit_only(repo, "a.txt", "msg")

    assert "git reset -- a.txt" in capsys.readouterr().err


def test_a_non_utf8_conflicted_path_does_not_break_the_idle_check(repo):
    name = b"conflict-\xff.txt"
    try:
        (repo / name.decode("utf-8", errors="surrogateescape")).write_text("base\n")
    except OSError:
        pytest.skip("the filesystem refuses non-UTF-8 file names")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "add")
    git(repo, "checkout", "-q", "-b", "other")
    (repo / name.decode("utf-8", errors="surrogateescape")).write_text("other\n")
    git(repo, "commit", "-q", "-am", "other")
    git(repo, "checkout", "-q", "-")
    (repo / name.decode("utf-8", errors="surrogateescape")).write_text("mine\n")
    git(repo, "commit", "-q", "-am", "mine")
    subprocess.run(["git", "-C", str(repo), "merge", "other"], capture_output=True)
    (repo / ".git" / "MERGE_HEAD").unlink()

    with pytest.raises(gitops.GitConflictsUnresolvedError):
        gitops.ensure_git_idle(repo)
