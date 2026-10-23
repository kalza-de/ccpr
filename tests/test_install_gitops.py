"""Tests for `ccpr.engine.gitops` -- git setup for `ccpr init`.

Uses real, throwaway temp git repos (via `git` subprocess calls) --
no mocking of git itself, since the whole point is to verify actual
git behaviour.
"""

from ccpr.engine.gitops import git_init, is_git_repo


def test_git_init_creates_a_working_repository(tmp_path):
    result = git_init(tmp_path)

    assert result.returncode == 0
    assert is_git_repo(tmp_path) is True
