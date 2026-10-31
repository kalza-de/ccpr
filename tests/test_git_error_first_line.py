"""A git failure reaches a message as git's first stderr line only; the full stderr stays on the exception."""

import shutil
import subprocess
from pathlib import Path

import pytest

from ccpr.engine import gitops, inbox
from ccpr.install import run as install_run
from ccpr.install.run import run_init

from _engine_test_helpers import commit_all, git, init_repo

FIRST_LINE = "fatal: detected dubious ownership in repository at /x"
ADVICE = "hint: to add an exception run git config --global --add safe.directory /x"
STDERR = f"{FIRST_LINE}\n{ADVICE}\n"
ADVICE_FRAGMENTS = ("hint:", "safe.directory", "git config")
HINT_FRAGMENT = "repeat the commit in a terminal"
FIXTURE_CCPR_ROOT = Path(__file__).resolve().parent / "fixtures" / "ccpr_root"


def _assert_first_line_only(message):
    assert FIRST_LINE in message
    for fragment in ADVICE_FRAGMENTS:
        assert fragment not in message
    assert ADVICE not in message


def _fail_git_subcommands(monkeypatch, *subcommands, fake_stderr=STDERR):
    """Make `gitops.run_git` fail with a two-line stderr for these subcommands; any other runs for real."""
    real = gitops.run_git

    def fake(argv, **kwargs):
        if argv[argv.index("-C") + 2] not in subcommands:
            return real(argv, **kwargs)
        stderr = fake_stderr if kwargs.get("text") else fake_stderr.encode()
        stdout = "" if kwargs.get("text") else b""
        return subprocess.CompletedProcess(argv, 128, stdout, stderr)

    monkeypatch.setattr(gitops, "run_git", fake)


@pytest.fixture
def repo(tmp_path):
    root = init_repo(tmp_path / "repo")
    (root / "a.txt").write_text("a\n")
    commit_all(root, "base")
    return root


def test_run_error_message_holds_only_the_first_stderr_line_and_stderr_keeps_all(repo, monkeypatch):
    _fail_git_subcommands(monkeypatch, "rev-parse")

    with pytest.raises(gitops.GitError) as excinfo:
        gitops.run(repo, ["rev-parse", "HEAD"])

    _assert_first_line_only(str(excinfo.value))
    assert excinfo.value.stderr == STDERR.strip()


def test_changed_paths_error_message_holds_only_the_first_stderr_line_and_stderr_keeps_all(repo, monkeypatch):
    _fail_git_subcommands(monkeypatch, "diff")

    with pytest.raises(gitops.GitError) as excinfo:
        gitops.changed_paths(repo, "HEAD", "HEAD")

    _assert_first_line_only(str(excinfo.value))
    assert excinfo.value.stderr == STDERR.strip()


def test_uncommitted_paths_error_message_holds_only_the_first_stderr_line_and_stderr_keeps_all(repo, monkeypatch):
    _fail_git_subcommands(monkeypatch, "status")

    with pytest.raises(gitops.GitError) as excinfo:
        gitops.uncommitted_paths(repo, ["a.txt"])

    _assert_first_line_only(str(excinfo.value))
    assert excinfo.value.stderr == STDERR.strip()


def test_commit_changes_failure_message_holds_only_the_first_line_tells_how_to_see_the_rest_and_keeps_stderr(
    repo, monkeypatch
):
    (repo / "a.txt").write_text("changed\n")
    _fail_git_subcommands(monkeypatch, "commit")

    with pytest.raises(gitops.CommitFailedError) as excinfo:
        gitops.commit_changes(repo, ["a.txt"], "msg")

    _assert_first_line_only(str(excinfo.value))
    assert "repeat the commit in a terminal" in str(excinfo.value)
    assert excinfo.value.stderr == STDERR.strip()
    assert excinfo.value.paths == ["a.txt"]


def test_failed_cleanup_error_holds_only_first_lines_tells_how_to_see_the_rest_and_keeps_stderr(repo, monkeypatch):
    commit_first, commit_advice = "fatal: commit failed here", "hint: the commit advice"
    reset_first, reset_advice = "fatal: reset failed there", "hint: the reset advice"
    commit_stderr = f"{commit_first}\n{commit_advice}\n"
    reset_stderr = f"{reset_first}\n{reset_advice}\n"
    (repo / "a.txt").write_text("changed\n")
    _fail_git_subcommands(monkeypatch, "commit", fake_stderr=commit_stderr)
    _fail_git_subcommands(monkeypatch, "reset", fake_stderr=reset_stderr)

    with pytest.raises(gitops.GitCleanupError) as excinfo:
        gitops.commit_paths(repo, ["a.txt"], "msg")

    message = str(excinfo.value)
    assert commit_first in message
    assert reset_first in message
    assert commit_advice not in message
    assert reset_advice not in message
    assert message.count("repeat the commit in a terminal") == 1
    assert f"({reset_first}) -- the human runs `git reset -- a.txt`" in message
    assert excinfo.value.stderr == reset_stderr.strip()
    assert excinfo.value.__cause__.stderr == commit_stderr.strip()


def test_git_init_failure_message_holds_only_the_first_stderr_line_and_stderr_keeps_all(tmp_path, monkeypatch):
    monkeypatch.setattr(
        install_run.gitops, "git_init", lambda path: subprocess.CompletedProcess([], 128, "", STDERR)
    )
    start = tmp_path / "plain"
    start.mkdir()

    with pytest.raises(install_run._GitInitDeclined) as excinfo:
        install_run._resolve_root_offering_git_init(start, False, lambda prompt: "y", True)

    _assert_first_line_only(str(excinfo.value))
    assert excinfo.value.stderr == STDERR.strip()


def _reject_commits_with_a_hook(repo):
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    git(repo, "config", "core.hooksPath", str(hooks))
    hook = hooks / "pre-commit"
    hook.write_text(f"#!/bin/sh\necho '{FIRST_LINE}' >&2\necho '{ADVICE}' >&2\nexit 1\n")
    hook.chmod(0o755)


def test_init_reports_a_failed_state_commit_with_only_the_first_stderr_line(tmp_path):
    ccpr_root = tmp_path / "ccpr_root"
    shutil.copytree(FIXTURE_CCPR_ROOT, ccpr_root)
    project = init_repo(tmp_path / "project")
    _reject_commits_with_a_hook(project)

    outcome = run_init(data_root=ccpr_root, project=project, non_interactive=True)

    message = "\n".join(outcome.errors)
    assert "could not commit the state directories" in message
    _assert_first_line_only(message)
    assert message.count(HINT_FRAGMENT) == 1


def test_inbox_ingest_reports_a_failed_commit_with_only_the_first_stderr_line(tmp_path):
    project = init_repo(tmp_path / "project")
    (project / "README.md").write_text("project\n")
    commit_all(project, "initial project state")
    incoming = project / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True)
    (incoming / "f1.md").write_text("not an entry\n")
    _reject_commits_with_a_hook(project)

    with pytest.raises(inbox.InboxCommitError) as excinfo:
        inbox.ingest(project)

    _assert_first_line_only(str(excinfo.value))
    assert str(excinfo.value).count(HINT_FRAGMENT) == 1


def test_commit_only_failure_message_holds_only_the_first_line_tells_how_to_see_the_rest_and_keeps_stderr(repo):
    (repo / "a.txt").write_text("changed\n")
    _reject_commits_with_a_hook(repo)

    with pytest.raises(gitops.GitError) as excinfo:
        gitops.commit_only(repo, "a.txt", "msg")

    message = str(excinfo.value)
    _assert_first_line_only(message)
    assert message.count(HINT_FRAGMENT) == 1
    assert FIRST_LINE in excinfo.value.stderr and ADVICE in excinfo.value.stderr


def test_commit_changes_failure_message_names_how_to_see_the_rest_exactly_once(repo):
    (repo / "a.txt").write_text("changed\n")
    _reject_commits_with_a_hook(repo)

    with pytest.raises(gitops.CommitFailedError) as excinfo:
        gitops.commit_changes(repo, ["a.txt"], "msg")

    assert str(excinfo.value).count(HINT_FRAGMENT) == 1
    assert excinfo.value.paths == ["a.txt"]


def test_staging_failure_is_not_a_commit_failure_and_carries_no_commit_hint(repo, monkeypatch):
    (repo / "a.txt").write_text("changed\n")
    _fail_git_subcommands(monkeypatch, "add")

    with pytest.raises(gitops.GitError) as excinfo:
        gitops.commit_only(repo, "a.txt", "msg")

    assert HINT_FRAGMENT not in str(excinfo.value)
