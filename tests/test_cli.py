"""Tests for the bin/ccpr entry point.

The entry point is executed as a real subprocess so these tests exercise
exactly what a user invoking `bin/ccpr` would see, including exit codes.
"""

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CCPR_BIN = REPO_ROOT / "bin" / "ccpr"


def run_ccpr(*args):
    return subprocess.run(
        [sys.executable, str(CCPR_BIN), *args],
        capture_output=True,
        text=True,
    )


def test_version_flag_prints_version_and_exits_zero():
    result = run_ccpr("--version")

    assert result.returncode == 0
    assert "ccpr" in result.stdout.lower()
    # A version string looks like "0.1.0" -- at least one dotted digit group.
    assert any(part.count(".") >= 1 and part.replace(".", "").isdigit()
               for part in result.stdout.split())


def test_help_flag_exits_zero():
    result = run_ccpr("--help")

    assert result.returncode == 0
    assert "usage" in result.stdout.lower()


def test_no_arguments_exits_zero_and_shows_usage():
    result = run_ccpr()

    assert result.returncode == 0
    assert "usage" in result.stdout.lower()


def test_unknown_subcommand_exits_non_zero_with_stderr_message():
    result = run_ccpr("this-command-does-not-exist")

    assert result.returncode != 0
    assert result.stderr.strip() != ""
    assert "this-command-does-not-exist" in result.stderr
    # Regression guard: argparse's default "invalid choice" error against
    # an empty subparser choice set renders a dangling "(choose from )",
    # which is confusing since no subcommands exist yet at all.
    assert "choose from" not in result.stderr
    assert "not implemented" in result.stderr.lower()


def test_bin_ccpr_is_executable():
    # README's install line runs the script directly via its shebang
    # (`.ccpr/bin/ccpr init`), not via `python3 bin/ccpr`. A missing +x
    # bit would silently break that path while every subprocess.run()
    # test above stays green, since sys.executable is invoked explicitly.
    assert os.access(CCPR_BIN, os.X_OK)
