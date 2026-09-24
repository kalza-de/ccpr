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


FIXTURES = REPO_ROOT / "tests" / "fixtures"


def test_check_valid_file_exits_zero_with_a_positive_summary():
    result = run_ccpr("check", str(FIXTURES / "playbooks" / "valid-playbook.md"))

    assert result.returncode == 0
    assert "1 file(s) checked, 0 error(s)" in result.stdout


def test_check_invalid_file_exits_one_with_a_path_line():
    result = run_ccpr("check", str(FIXTURES / "playbooks" / "invalid-playbook.md"))

    assert result.returncode == 1
    assert str(FIXTURES / "playbooks" / "invalid-playbook.md") in result.stdout


def test_check_on_repo_discovers_the_shipped_agents_and_playbooks():
    # agents/ ships 15 subagent definitions (IC-25); playbooks/ and
    # phases/ now ship the first real playbook, `tutor` (IC-27): one
    # playbook file, one phase manifest, one step file. The "zero
    # files found is not a pass" invariant itself is covered against an
    # explicit empty directory below, independent of repo content.
    result = run_ccpr("check")

    assert result.returncode == 0
    assert "18 file(s) checked, 0 error(s)" in result.stdout


def test_check_explicit_empty_directory_exits_three(tmp_path):
    result = run_ccpr("check", str(tmp_path))

    assert result.returncode == 3


def test_check_nonexistent_path_is_a_usage_error():
    result = run_ccpr("check", "does/not/exist.md")

    assert result.returncode == 2
    assert result.stderr.strip() != ""


def test_check_multiple_valid_files_are_all_reported():
    result = run_ccpr(
        "check",
        str(FIXTURES / "playbooks" / "valid-playbook.md"),
        str(FIXTURES / "agents" / "valid-agent.md"),
        str(FIXTURES / "phases" / "p5-implementation" / "manifest.md"),
        str(FIXTURES / "phases" / "p5-implementation" / "implement.md"),
        str(FIXTURES / "ccpr.config.yml"),
    )

    assert result.returncode == 0
    assert "5 file(s) checked, 0 error(s)" in result.stdout


def test_check_same_file_reached_twice_is_only_counted_once():
    # A directory argument and a file argument inside it can both
    # resolve to the same file; it must not be double-counted/printed.
    result = run_ccpr(
        "check",
        str(FIXTURES / "playbooks"),
        str(FIXTURES / "playbooks" / "valid-playbook.md"),
    )

    assert result.returncode == 1  # invalid-playbook.md in that dir still has issues
    assert "2 file(s) checked" in result.stdout


def test_unknown_subcommand_still_fails_now_that_check_exists():
    result = run_ccpr("still-not-a-real-command")

    assert result.returncode != 0
    assert "not implemented" in result.stderr.lower()
