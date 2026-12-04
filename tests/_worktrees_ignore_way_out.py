"""The way out of the refusal that names `ccpr init`, followed from the message text (not collected by pytest)."""

import re
import subprocess
from pathlib import Path

from _cli_engine_test_helpers import ccpr_argv, ccpr_env, commit_all

REAL_ENV = ccpr_env(Path(__file__).resolve().parent.parent / "src")


def follow_the_way_out(project_root, refusal):
    """Run the `ccpr ...` command a refusal names in backticks (`ccpr init`) against `project_root` with the
    working tree's own ccpr, then commit what it wrote (the message says to commit .gitignore)."""
    commands = re.findall(r"`(ccpr [^`]+)`", refusal)
    assert commands == ["ccpr init"], refusal
    assert "commit .gitignore" in refusal
    result = subprocess.run(
        ccpr_argv(*commands[0].split()[1:], "--project", str(project_root), "--non-interactive"),
        capture_output=True,
        text=True,
        env=REAL_ENV,
    )
    assert result.returncode == 0, result.stderr
    commit_all(project_root, "ignore the worktrees")
