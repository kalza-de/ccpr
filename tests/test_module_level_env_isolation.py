"""An env snapshot taken at import time carries the suite's isolation too.

Several test modules copy `os.environ` at module level (`CCPR_ENV = ccpr_env(...)`),
which runs during collection, before any per-test fixture. The snapshot here is
taken the same way, so these tests fail when the isolation is only applied per test.
"""

import os
import subprocess
from pathlib import Path

from tests._cli_engine_test_helpers import REPO_ROOT, ccpr_env

SNAPSHOT = ccpr_env(REPO_ROOT / "src")


def _git(cwd, *args, env):
    return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True).stdout


def test_snapshot_pins_global_git_config_to_a_file_with_an_identity():
    global_file = Path(SNAPSHOT["GIT_CONFIG_GLOBAL"])

    assert global_file.is_file()
    entries = _git(None, "config", "--file", str(global_file), "--list", env=SNAPSHOT).splitlines()
    keys = {line.split("=", 1)[0] for line in entries}
    assert {"user.name", "user.email"} <= keys
    assert "init.defaultbranch=main" in entries


def test_snapshot_ignores_the_system_git_config():
    assert SNAPSHOT["GIT_CONFIG_SYSTEM"] == os.devnull


def test_snapshot_points_ccpr_config_dir_away_from_the_real_home():
    config_dir = Path(SNAPSHOT["CCPR_CONFIG_DIR"])

    assert not config_dir.is_relative_to(Path.home() / ".config" / "ccpr")
    assert not config_dir.is_relative_to(Path.home())


def test_snapshot_carries_no_session_id():
    assert "CCPR_SESSION_ID" not in SNAPSHOT


def test_git_started_with_the_snapshot_commits_in_a_fresh_repository(tmp_path):
    _git(tmp_path, "init", "-q", env=SNAPSHOT)

    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "x", env=SNAPSHOT)

    assert _git(tmp_path, "symbolic-ref", "--short", "HEAD", env=SNAPSHOT).strip() == "main"
