"""Every test sees one pinned global git config, never the user's own."""

import os
import subprocess
from pathlib import Path


def _git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def test_global_git_config_of_every_test_is_the_pinned_file():
    global_file = Path(os.environ["GIT_CONFIG_GLOBAL"])

    assert not global_file.is_relative_to(Path.home())
    assert os.environ["GIT_CONFIG_SYSTEM"] == os.devnull
    entries = _git(None, "config", "--global", "--list").splitlines()
    keys = sorted(line.split("=", 1)[0] for line in entries)
    assert keys == ["init.defaultbranch", "user.email", "user.name"]
    assert "init.defaultbranch=main" in entries


def test_a_fresh_repository_starts_on_main_and_commits_without_local_identity(tmp_path):
    _git(tmp_path, "init", "-q")

    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "x")

    assert _git(tmp_path, "symbolic-ref", "--short", "HEAD").strip() == "main"
