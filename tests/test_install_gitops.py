"""Tests for `ccpr.install.gitops` -- git repo detection and setup.

Uses real, throwaway temp git repos (via `git` subprocess calls) --
no mocking of git itself, since the whole point is to verify actual
git behaviour.
"""

import subprocess

import pytest

from ccpr.install.gitops import (
    git_init,
    is_empty_directory,
    is_git_repository,
    submodule_update_init,
)


def _run(args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)


def test_plain_directory_is_not_a_git_repository(tmp_path):
    assert is_git_repository(tmp_path) is False


def test_git_init_ed_directory_is_a_git_repository(tmp_path):
    _run(["git", "init"], cwd=tmp_path)

    assert is_git_repository(tmp_path) is True


def test_git_init_creates_a_working_repository(tmp_path):
    result = git_init(tmp_path)

    assert result.returncode == 0
    assert is_git_repository(tmp_path) is True


def test_is_empty_directory_true_for_empty_dir(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()

    assert is_empty_directory(empty) is True


def test_is_empty_directory_false_for_dir_with_content(tmp_path):
    populated = tmp_path / "populated"
    populated.mkdir()
    (populated / "file.txt").write_text("hi")

    assert is_empty_directory(populated) is False


def test_is_empty_directory_false_for_missing_path(tmp_path):
    assert is_empty_directory(tmp_path / "does-not-exist") is False


@pytest.fixture
def bare_submodule_repo(tmp_path):
    """A bare repo with one commit, usable as a real `git submodule add` target."""
    bare = tmp_path / "submodule-origin.git"
    _run(["git", "init", "--bare", str(bare)], cwd=tmp_path)

    seed = tmp_path / "seed"
    seed.mkdir()
    _run(["git", "init"], cwd=seed)
    _run(["git", "config", "user.email", "test@example.invalid"], cwd=seed)
    _run(["git", "config", "user.name", "Test"], cwd=seed)
    (seed / "marker.txt").write_text("submodule content\n")
    _run(["git", "add", "marker.txt"], cwd=seed)
    _run(["git", "commit", "-m", "seed commit"], cwd=seed)
    _run(["git", "push", str(bare), "HEAD:main"], cwd=seed)

    return bare


def test_submodule_update_init_populates_an_empty_submodule_dir(tmp_path, bare_submodule_repo, monkeypatch):
    # A local filesystem submodule URL (used here only to fake a real
    # remote without network access) needs an explicit opt-in on
    # modern git -- see CVE-2022-39253. Production ccpr usage always
    # registers a real https/ssh submodule URL, so this is a
    # test-only workaround, not something `ccpr.install.gitops`
    # itself needs to set.
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")

    project = tmp_path / "project"
    project.mkdir()
    _run(["git", "init"], cwd=project)
    _run(["git", "config", "user.email", "test@example.invalid"], cwd=project)
    _run(["git", "config", "user.name", "Test"], cwd=project)
    _run(["git", "submodule", "add", str(bare_submodule_repo), ".ccpr"], cwd=project)
    _run(["git", "commit", "-m", "add submodule"], cwd=project)

    # Simulate a plain `git clone` of `project` that left `.ccpr/` as an
    # empty placeholder directory (submodule content not checked out).
    clone = tmp_path / "clone"
    _run(["git", "clone", str(project), str(clone)], cwd=tmp_path)
    assert is_empty_directory(clone / ".ccpr") is True

    result = submodule_update_init(clone)

    assert result.returncode == 0
    assert (clone / ".ccpr" / "marker.txt").read_text() == "submodule content\n"
    assert is_empty_directory(clone / ".ccpr") is False
