"""`gitops.project_root`: the main checkout, found from the git common
directory, whatever the start directory (a subdirectory, a linked worktree,
a symlink) and whichever source names it (`--project`, `CLAUDE_PROJECT_DIR`,
the working directory).
"""

import os
import subprocess
from pathlib import Path

import pytest

from ccpr.engine import gitops
from ccpr.errors import EngineError


def _git(root, *args):
    result = subprocess.run(
        ["git", "-c", "protocol.file.allow=always", "-C", str(root), *args], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def _init_repo(root):
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")
    (root / "f.txt").write_text("x")
    _git(root, "add", "f.txt")
    _git(root, "commit", "-q", "-m", "init")
    return root.resolve()


@pytest.fixture
def repo(tmp_path):
    return _init_repo(tmp_path / "repo")


def test_root_of_the_main_checkout_top_level(repo):
    assert gitops.project_root(repo, env={}) == repo


def test_root_from_a_subdirectory(repo):
    sub = repo / "a" / "b"
    sub.mkdir(parents=True)

    assert gitops.project_root(sub, env={}) == repo


def test_root_from_a_linked_worktree_is_the_main_checkout(repo):
    worktree = repo.parent / "repo.worktrees" / "x"
    _git(repo, "worktree", "add", str(worktree), "-b", "item/x")
    (worktree / "deep").mkdir()

    assert gitops.project_root(worktree, env={}) == repo
    assert gitops.project_root(worktree / "deep", env={}) == repo


def test_project_argument_pointing_at_a_subdirectory_gives_the_root(repo):
    sub = repo / "sub"
    sub.mkdir()

    assert gitops.project_root(sub, env={}, cwd=repo.parent) == repo


def test_claude_project_dir_beats_the_working_directory(repo, tmp_path):
    other = _init_repo(tmp_path / "other")

    assert gitops.project_root(env={"CLAUDE_PROJECT_DIR": str(repo)}, cwd=other) == repo


def test_project_argument_beats_claude_project_dir(repo, tmp_path):
    other = _init_repo(tmp_path / "other")

    assert gitops.project_root(other, env={"CLAUDE_PROJECT_DIR": str(repo)}) == other


def test_empty_claude_project_dir_falls_through_to_the_working_directory(repo):
    assert gitops.project_root(env={"CLAUDE_PROJECT_DIR": ""}, cwd=repo) == repo


def test_working_directory_defaults_to_the_process_cwd(repo, monkeypatch):
    monkeypatch.chdir(repo)

    assert gitops.project_root(env={}) == repo


def test_symlinked_start_directory_gives_the_resolved_real_root(repo, tmp_path):
    (repo / "sub").mkdir()
    link = tmp_path / "link"
    link.symlink_to(repo)
    sublink = tmp_path / "sublink"
    sublink.symlink_to(repo / "sub")

    assert gitops.project_root(link, env={}) == repo
    assert gitops.project_root(sublink, env={}) == repo


def test_missing_start_directory_is_an_error_naming_it(tmp_path):
    missing = tmp_path / "nope"

    with pytest.raises(gitops.ProjectRootError, match="nope") as excinfo:
        gitops.project_root(missing, env={})

    assert isinstance(excinfo.value, EngineError)
    assert "does not exist" in str(excinfo.value)


def test_start_directory_that_is_a_file_is_an_error_naming_it(tmp_path):
    a_file = tmp_path / "file.txt"
    a_file.write_text("x")

    with pytest.raises(gitops.ProjectRootError, match="file.txt") as excinfo:
        gitops.project_root(a_file, env={})

    assert "not a directory" in str(excinfo.value)


def test_outside_a_git_repository_is_an_error_naming_the_start_directory(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()

    with pytest.raises(gitops.ProjectRootError, match="plain") as excinfo:
        gitops.project_root(plain, env={})

    assert "not inside a git repository" in str(excinfo.value)
    assert isinstance(excinfo.value, gitops.NotAGitRepositoryError)


def test_a_repository_git_refuses_to_open_is_a_plain_project_root_error_carrying_gits_reason(tmp_path, monkeypatch):
    repo = _init_repo(tmp_path / "repo")
    monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")

    with pytest.raises(gitops.ProjectRootError, match="repo") as excinfo:
        gitops.project_root(repo, env={})

    assert not isinstance(excinfo.value, gitops.NotAGitRepositoryError)
    assert str(repo) in str(excinfo.value)
    assert "dubious ownership" in str(excinfo.value)
    assert "\n" not in str(excinfo.value)
    assert "safe.directory" not in str(excinfo.value)
    assert "git config" not in str(excinfo.value)


def test_only_the_first_line_of_gits_multi_line_advice_reaches_the_project_root_error(tmp_path, monkeypatch):
    advice = (
        "fatal: detected dubious ownership in repository at '/x'\n"
        "To add an exception for this directory, call:\n\n"
        "\tgit config --global --add safe.directory /x\n"
    )

    def refuse(_start, *, env=None):
        raise gitops.GitError("git rev-parse failed", stderr=advice)

    monkeypatch.setattr(gitops, "common_dir", refuse)

    with pytest.raises(gitops.ProjectRootError) as excinfo:
        gitops.project_root(tmp_path, env={})

    message = str(excinfo.value)
    assert "detected dubious ownership" in message
    assert str(tmp_path) in message
    assert "\n" not in message
    assert "git config" not in message
    assert "safe.directory" not in message
    assert excinfo.value.__cause__.stderr == advice


def _what_git_says(directory):
    """The first non-empty stderr line of git's own refusal for `directory`, untranslated;
    its wording differs between git versions (2.55: "not a git repository: (null)").
    """
    result = subprocess.run(
        ["git", "-C", str(directory), "rev-parse", "--git-common-dir"],
        capture_output=True,
        text=True,
        env={**os.environ, "LC_ALL": "C", "LANGUAGE": "C"},
    )
    assert result.returncode != 0, result.stdout
    return next(line.strip() for line in result.stderr.splitlines() if line.strip())


def test_a_corrupt_git_file_is_a_plain_project_root_error_carrying_gits_reason(tmp_path):
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / ".git").write_text("gitdir: /nonexistent\n")

    with pytest.raises(gitops.ProjectRootError, match="broken") as excinfo:
        gitops.project_root(broken, env={})

    assert not isinstance(excinfo.value, gitops.NotAGitRepositoryError)
    assert f"git says: {_what_git_says(broken)}" in str(excinfo.value)
    assert "\n" not in str(excinfo.value)


def _git_translates_non_repository_error(directory, language, locale_name):
    def stderr_under(env_overrides):
        env = {**os.environ, **env_overrides}
        result = subprocess.run(
            ["git", "-C", str(directory), "rev-parse", "--git-common-dir"], capture_output=True, text=True, env=env
        )
        return result.stderr

    english = stderr_under({"LANGUAGE": "", "LC_ALL": "C"})
    translated = stderr_under({"LANGUAGE": language, "LC_ALL": locale_name})
    return bool(translated) and translated != english


@pytest.mark.parametrize("language", ["de", "fr"])
def test_outside_a_git_repository_is_recognised_whatever_language_git_speaks(tmp_path, monkeypatch, language):
    plain = tmp_path / "plain"
    plain.mkdir()
    locale_name = f"{language}_{language.upper()}.UTF-8"
    if not _git_translates_non_repository_error(plain, language, locale_name):
        pytest.skip(f"git does not print translated messages under {locale_name} on this machine")
    monkeypatch.setenv("LANGUAGE", language)
    monkeypatch.setenv("LC_ALL", locale_name)

    with pytest.raises(gitops.NotAGitRepositoryError):
        gitops.project_root(plain, env={})


def test_separate_git_dir_is_an_error_naming_the_start_directory(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "--separate-git-dir", str(tmp_path / "elsewhere"))

    with pytest.raises(gitops.ProjectRootError, match="work") as excinfo:
        gitops.project_root(work, env={})

    assert "not named .git" in str(excinfo.value)
    assert not isinstance(excinfo.value, gitops.NotAGitRepositoryError)


def test_a_renamed_git_dir_behind_a_link_is_an_error_that_names_the_link_case(tmp_path):
    real = _init_repo(tmp_path / "real")
    work = tmp_path / "work"
    work.mkdir()
    (tmp_path / "store").mkdir()
    (tmp_path / "real" / ".git").rename(tmp_path / "store" / "repo-git")
    (work / ".git").symlink_to(tmp_path / "store" / "repo-git")

    with pytest.raises(gitops.ProjectRootError, match="work") as excinfo:
        gitops.project_root(work, env={})

    assert "not named .git" in str(excinfo.value)
    assert ".git symlink" in str(excinfo.value)
    assert real.exists()


def test_submodule_is_an_error_naming_the_start_directory(tmp_path):
    inner = _init_repo(tmp_path / "inner")
    outer = _init_repo(tmp_path / "outer")
    _git(outer, "submodule", "add", "-q", str(inner), "sub")

    with pytest.raises(gitops.ProjectRootError, match="sub") as excinfo:
        gitops.project_root(outer / "sub", env={})

    assert "not named .git" in str(excinfo.value)


def test_start_directory_is_the_project_argument_then_claude_project_dir_then_cwd(tmp_path):
    cwd = tmp_path / "cwd"
    assert gitops.start_directory(tmp_path / "p", env={"CLAUDE_PROJECT_DIR": "/e"}, cwd=cwd) == tmp_path / "p"
    assert gitops.start_directory(env={"CLAUDE_PROJECT_DIR": "/e"}, cwd=cwd) == Path("/e")
    assert gitops.start_directory(env={"CLAUDE_PROJECT_DIR": ""}, cwd=cwd) == cwd
