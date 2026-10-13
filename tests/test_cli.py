"""Tests for the `python -m ccpr` entry point.

The entry point is executed as a real subprocess so these tests exercise
exactly what a user invoking `ccpr` would see, including exit codes.
"""

from ccpr.paths import data_root
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from _cli_engine_test_helpers import ccpr_argv, ccpr_env
from ccpr.schema.check import DEFAULT_SCAN_DIRS

REPO_ROOT = Path(__file__).resolve().parent.parent
CCPR_BIN = REPO_ROOT / "bin" / "ccpr"
CCPR_ENV = ccpr_env(REPO_ROOT / "src")


def run_ccpr(*args):
    return subprocess.run(
        ccpr_argv(*args),
        capture_output=True,
        text=True,
        env=CCPR_ENV,
    )


def test_version_flag_prints_version_and_exits_zero():
    result = run_ccpr("--version")

    assert result.returncode == 0
    assert "ccpr" in result.stdout.lower()
    assert re.fullmatch(r"ccpr \d+(\.\d+)*\S*", result.stdout.strip())


def test_version_falls_back_when_package_metadata_is_missing(monkeypatch):
    import importlib.metadata

    import ccpr

    def missing(name):
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "version", missing)

    assert ccpr._installed_version() == "0+unknown"


def test_main_without_argv_reads_sys_argv(monkeypatch, capsys):
    from ccpr.cli import main

    monkeypatch.setattr(sys, "argv", ["ccpr", "--version"])

    with pytest.raises(SystemExit) as exit_info:
        main()

    assert exit_info.value.code == 0
    assert capsys.readouterr().out.startswith("ccpr ")


def test_main_with_explicit_empty_argv_ignores_sys_argv(monkeypatch, capsys):
    from ccpr.cli import main

    monkeypatch.setattr(sys, "argv", ["ccpr", "--version"])

    main([])

    assert not capsys.readouterr().out.startswith("ccpr ")


def test_help_flag_exits_zero():
    result = run_ccpr("--help")

    assert result.returncode == 0
    assert "usage" in result.stdout.lower()


def test_help_lists_the_start_command():
    result = run_ccpr("--help")

    assert "check, init, config, start" in result.stdout


def test_cli_runs_with_stdin_closed():
    result = subprocess.run(
        ccpr_argv("--version"),
        capture_output=True,
        text=True,
        env=CCPR_ENV,
        preexec_fn=lambda: os.close(0),
    )

    assert result.returncode == 0
    assert "Traceback" not in result.stderr


def test_no_arguments_exits_zero_and_shows_usage():
    result = run_ccpr()

    assert result.returncode == 0
    assert "usage" in result.stdout.lower()


def test_unknown_subcommand_exits_non_zero_with_stderr_message():
    result = run_ccpr("this-command-does-not-exist")

    assert result.returncode == 2  # a usage error, like every other one
    assert result.stderr.strip() != ""
    assert "this-command-does-not-exist" in result.stderr
    # Regression guard: argparse's default "invalid choice" error against
    # an empty subparser choice set renders a dangling "(choose from )",
    # which is confusing since no subcommands exist yet at all.
    assert "choose from" not in result.stderr
    assert "unknown command" in result.stderr


def test_bin_ccpr_is_executable():
    # README's install line runs the script directly via its shebang
    # (`.ccpr/bin/ccpr init`), not via `python3 bin/ccpr`. A missing +x
    # bit would silently break that path while every subprocess.run()
    # test above stays green, since sys.executable is invoked explicitly.
    assert os.access(CCPR_BIN, os.X_OK)


FIXTURES = REPO_ROOT / "tests" / "fixtures"


def test_check_valid_file_exits_zero_with_a_positive_summary():
    result = run_ccpr("check", str(FIXTURES / "recipes" / "valid-recipe.md"))

    assert result.returncode == 0
    assert "1 file(s) checked, 0 error(s)" in result.stdout


def test_check_invalid_file_exits_one_with_a_path_line():
    result = run_ccpr("check", str(FIXTURES / "recipes" / "invalid-recipe.md"))

    assert result.returncode == 1
    assert str(FIXTURES / "recipes" / "invalid-recipe.md") in result.stdout


def test_check_on_repo_discovers_the_shipped_agents_recipes_and_phases():
    # agents/ ships 15 subagent definitions (IC-25); recipes/ ships
    # the tutor recipe (IC-27); phases/ ships tutor's explain phase
    # (IC-27) plus the holistic-review and retro library phases
    # (IC-26). The exact count is derived from the same directories
    # `ccpr check` itself scans (DEFAULT_SCAN_DIRS) rather than
    # hard-coded, so this test never needs bumping again as more of any
    # of these ship -- only the "zero files found is not a pass"
    # invariant is worth pinning as a literal, and that's covered
    # against an explicit empty directory below, independent of repo
    # content.
    expected_count = sum(
        len(list((data_root() / sub).rglob("*.md")))
        for sub in DEFAULT_SCAN_DIRS
        if (data_root() / sub).is_dir()
    )
    assert expected_count > 0

    result = run_ccpr("check")

    assert result.returncode == 0
    assert f"{expected_count} file(s) checked, 0 error(s)" in result.stdout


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
        str(FIXTURES / "recipes" / "valid-recipe.md"),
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
        str(FIXTURES / "recipes"),
        str(FIXTURES / "recipes" / "valid-recipe.md"),
    )

    assert result.returncode == 1  # invalid-recipe.md in that dir still has issues
    assert "2 file(s) checked" in result.stdout


def test_unknown_subcommand_still_fails_now_that_check_exists():
    result = run_ccpr("still-not-a-real-command")

    assert result.returncode == 2
    assert "unknown command" in result.stderr


def test_start_is_dispatched_and_refuses_without_a_terminal():
    result = subprocess.run(
        ccpr_argv("start"),
        capture_output=True,
        text=True,
        env=CCPR_ENV,
        stdin=subprocess.DEVNULL,
    )

    assert result.returncode == 2
    assert "terminal" in result.stderr


SUBCOMMAND_GROUPS = {
    "step": ["done"],
    "config": ["detect", "write", "show"],
    "item": ["add", "show", "list", "set"],
    "milestone": ["add", "list"],
    "sprint": ["start", "list"],
}


@pytest.mark.parametrize("flag", ["--help", "-h"])
@pytest.mark.parametrize("group", sorted(SUBCOMMAND_GROUPS))
def test_help_flag_on_a_subcommand_group_lists_its_subcommands_and_exits_zero(group, flag):
    result = run_ccpr(group, flag)

    assert result.returncode == 0, result.stderr
    assert f"usage: ccpr {group}" in result.stdout
    for subcommand in SUBCOMMAND_GROUPS[group]:
        assert subcommand in result.stdout


def test_resolver_errors_find_ccpr_local_in_a_checkout_that_is_not_a_submodule(tmp_path):
    from ccpr.cli import _resolver_errors

    (tmp_path / ".ccpr-local" / "playbooks").mkdir(parents=True)

    errors = _resolver_errors(tmp_path)

    assert [e.file for e in errors] == [str(tmp_path / ".ccpr-local" / "playbooks")]
