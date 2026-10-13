"""`run_in_shell` hands the shell the test's `CCPR_CONFIG_DIR`, so a real ccpr
started from a shim never falls back to the user's `~/.config/ccpr`."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _hook_shell_helpers import SHELLS, run_in_shell  # noqa: E402


@pytest.mark.parametrize("shell", SHELLS)
def test_run_in_shell_forwards_the_autouse_config_dir(shell, tmp_path):
    result = run_in_shell(shell, 'echo "$CCPR_CONFIG_DIR"', tmp_path)

    assert result.stdout.strip() == os.environ["CCPR_CONFIG_DIR"]


@pytest.mark.parametrize("shell", SHELLS)
def test_run_in_shell_does_not_forward_the_session_id(shell, tmp_path, monkeypatch):
    monkeypatch.setenv("CCPR_SESSION_ID", "leaky")

    result = run_in_shell(shell, 'echo "[$CCPR_SESSION_ID]"', tmp_path)

    assert result.stdout.strip() == "[]"
