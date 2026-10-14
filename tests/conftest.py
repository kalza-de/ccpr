"""Shared pytest fixtures/setup.

Tests import the package by adding src/ to
sys.path, whether or not ccpr is also installed.
"""

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "src"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


@pytest.fixture(autouse=True)
def _isolate_ccpr_config_dir(monkeypatch, tmp_path):
    """Points `CCPR_CONFIG_DIR` at a fresh per-test tmp directory by
    default, for every single test in the suite -- a security review
    (IC-45 follow-up) found nothing previously stopped a test that
    forgot its own `credentials_dir`-style fixture from silently
    reading/writing the real `~/.config/ccpr` (or `%APPDATA%\\ccpr`).

    A test that deliberately exercises the platform-default location
    (see `test_credentials_dir_defaults_to_dot_config_ccpr_on_linux`)
    still works: it calls `monkeypatch.delenv("CCPR_CONFIG_DIR", ...)`
    itself, on the same per-test `monkeypatch` instance this fixture
    already used, which simply undoes this fixture's `setenv` again.
    A test with its own `credentials_dir`-style fixture also still
    works: fixture teardown/setup order runs this autouse fixture
    first, so a later, more specific `setenv` call from the test's own
    fixture wins.
    """
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / ".ccpr-config-dir-autouse"))
    # An ambient session id (a test run started from inside a Claude Code
    # session) must not leak into the CLI subprocesses of tests that pass no env.
    monkeypatch.delenv("CCPR_SESSION_ID", raising=False)


@pytest.fixture(autouse=True)
def _isolate_project_root_sources(monkeypatch, tmp_path):
    """Starts every test in an empty, non-git tmp directory with no
    `CLAUDE_PROJECT_DIR`, so an implicit project root can never resolve to
    this repository (whose `ccpr.config.yml` names a real tracker instance).
    A test that needs another working directory or project passes it
    explicitly (absolute path, `--project`, or its own `monkeypatch`).
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
