"""`ccpr init` has git ignore the worktrees directory through the managed `.gitignore` block."""

import subprocess
from pathlib import Path

from ccpr.install.agents import GITIGNORE_MANAGED_END, GITIGNORE_MANAGED_START

from _cli_engine_test_helpers import ccpr_argv, ccpr_env, git, init_repo

CCPR_ENV = ccpr_env(Path(__file__).resolve().parent.parent / "src")


def _init(project):
    return subprocess.run(
        ccpr_argv("init", "--project", str(project), "--non-interactive"),
        capture_output=True,
        text=True,
        env=CCPR_ENV,
    )


def _project(tmp_path):
    return init_repo(tmp_path / "project", ignore_worktrees=False)


def _block(project):
    lines = (project / ".gitignore").read_text(encoding="utf-8").splitlines()
    return lines[lines.index(GITIGNORE_MANAGED_START) + 1 : lines.index(GITIGNORE_MANAGED_END)]


def _is_ignored(project, path):
    return subprocess.run(["git", "-C", str(project), "check-ignore", "-q", "--", path]).returncode == 0


def test_init_writes_the_worktrees_directory_into_the_managed_gitignore_block(tmp_path):
    project = _project(tmp_path)
    assert not _is_ignored(project, ".ccpr-worktrees/x")

    result = _init(project)

    assert result.returncode == 0, result.stderr
    assert _block(project).count(".ccpr-worktrees/") == 1
    assert _is_ignored(project, ".ccpr-worktrees/x")
    assert git(project, "status", "--porcelain", "--", ".ccpr-worktrees") == ""


def test_a_second_init_leaves_gitignore_unchanged(tmp_path):
    project = _project(tmp_path)
    _init(project)
    before = (project / ".gitignore").read_bytes()

    result = _init(project)

    assert result.returncode == 0, result.stderr
    assert (project / ".gitignore").read_bytes() == before


def test_init_keeps_the_users_own_gitignore_lines_and_a_foreign_worktrees_line(tmp_path):
    project = _project(tmp_path)
    (project / ".gitignore").write_text("node_modules/\n.ccpr-worktrees/\nbuild/\n", encoding="utf-8")

    result = _init(project)

    assert result.returncode == 0, result.stderr
    lines = (project / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert lines[:3] == ["node_modules/", ".ccpr-worktrees/", "build/"]
    assert _block(project).count(".ccpr-worktrees/") == 1
