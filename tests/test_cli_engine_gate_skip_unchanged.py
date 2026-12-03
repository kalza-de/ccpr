"""`skip_unchanged_commands` through the real CLI: the build gate records a passed `tests`, the definition of
done skips it on the same tree, and `ccpr gate --full` / `ccpr gate-manual --full` force the run. A counting
command shows whether `tests` ran."""

import json

import pytest
from _cli_engine_test_helpers import ccpr_data_dir, commit_all, run_ccpr
from _run_worktree_test_helpers import commit_file, land
from _run_worktree_test_helpers import project as worktree_project

RECIPE = """\
---
id: skipper
version: 1
title: Build, then the definition of done
summary: A recipe in a worktree whose phase and definition of done run the tests.
work_item:
  mode: none
worktree: true
phases:
  - use: buildit
dod:
  - type: command
    run: tests
---
# Build, then the definition of done
"""

PHASE = """\
---
id: buildit
title: Build it
tags: []
team: []
inputs: []
outputs: []
steps:
  - do-it
exit:
  - type: command
    run: tests
---
# Build it
"""

STEP = """\
---
id: do-it
agent: orchestrator
---
Do it.
"""


def _skipper_project(tmp_path, *, switch):
    """A project whose `tests` command appends a line to a log outside it; returns `(root, runs so far)`."""
    log = tmp_path / "tests-ran.log"
    script = tmp_path / "count.sh"
    script.write_text(f"#!/bin/sh\necho ran >> '{log}'\n", encoding="utf-8")
    script.chmod(0o755)
    root = worktree_project(tmp_path, setup=None, tests=str(script))
    data = ccpr_data_dir(root)
    (data / "recipes" / "skipper.md").write_text(RECIPE, encoding="utf-8")
    (data / "phases" / "buildit").mkdir()
    (data / "phases" / "buildit" / "manifest.md").write_text(PHASE, encoding="utf-8")
    (data / "phases" / "buildit" / "do-it.md").write_text(STEP, encoding="utf-8")
    if switch:
        config = root / "ccpr.config.yml"
        config.write_text(
            config.read_text(encoding="utf-8") + "skip_unchanged_commands:\n  - tests\n", encoding="utf-8"
        )
        commit_all(root, "switch skipping on")
    return root, lambda: len(log.read_text(encoding="utf-8").splitlines()) if log.exists() else 0


def _at_the_dod(root):
    """Start a run, finish its build phase through its gate (which runs `tests` once) and return its run id."""
    started = run_ccpr(root, "runs", "start", "skipper", "--json")
    assert started.returncode == 0, started.stderr
    run_id = json.loads(started.stdout)["run"]
    assert run_ccpr(root, "step", "done", "do-it").returncode == 0
    built = run_ccpr(root, "gate", "--json")
    assert built.returncode == 0, built.stdout + built.stderr
    return run_id


def _dod_criterion(result):
    report = json.loads(result.stdout)
    return report, next(c for c in report["criteria"] if c["id"] == "dod[0]")


def test_gate_without_full_skips_it(tmp_path):
    root, runs_so_far = _skipper_project(tmp_path, switch=True)
    _at_the_dod(root)

    result = run_ccpr(root, "gate", "--json")

    assert result.returncode == 0, result.stdout + result.stderr
    report, criterion = _dod_criterion(result)
    assert criterion["detail"].startswith(
        "skipped: `tests` already passed on this tree in phase buildit, gate attempt 1"
    )
    assert report["verdict"] == "passed"
    assert runs_so_far() == 1


@pytest.mark.parametrize("command", ["gate", "gate-manual"])
def test_gate_full_runs_the_dod_command_although_the_tree_matches(tmp_path, command):
    root, runs_so_far = _skipper_project(tmp_path, switch=True)
    _at_the_dod(root)

    result = run_ccpr(root, command, "--full", "--json")

    assert result.returncode == 0, result.stdout + result.stderr
    _report, criterion = _dod_criterion(result)
    assert criterion["status"] == "pass"
    assert not criterion["detail"].startswith("skipped")
    assert runs_so_far() == 2


def test_a_run_through_the_cli_skips_the_dod_tests_after_a_review_with_no_code_change(tmp_path):
    root, runs_so_far = _skipper_project(tmp_path, switch=True)
    run_id = _at_the_dod(root)
    commit_file(root, f".ccpr-docs/reviews/{run_id}-review.md", "reviewed\n", "review report")
    commit_file(root, f".ccpr-docs/retros/{run_id}-retro-1.md", "retro\n", "retro")
    landed = land(root)
    assert landed.returncode == 0, landed.stderr

    result = run_ccpr(root, "gate", "--json")

    assert result.returncode == 0, result.stdout + result.stderr
    report, criterion = _dod_criterion(result)
    assert criterion["detail"].startswith("skipped: `tests` already passed")
    assert report["closed"] is True
    assert runs_so_far() == 1


@pytest.mark.parametrize("args", [[], ["--full"]], ids=["plain", "full"])
def test_the_switch_off_run_never_skips(tmp_path, args):
    root, runs_so_far = _skipper_project(tmp_path, switch=False)
    run_id = _at_the_dod(root)

    result = run_ccpr(root, "gate", *args, "--json")

    assert result.returncode == 0, result.stdout + result.stderr
    report, criterion = _dod_criterion(result)
    assert not criterion["detail"].startswith("skipped")
    assert runs_so_far() == 2
    assert "command_passes" not in (root / ".ccpr-state" / "runs" / f"{run_id}.md").read_text(encoding="utf-8")
    assert "command_passes" not in report


def test_a_failed_full_run_drops_the_record_so_the_next_gate_runs_the_command(tmp_path):
    flag = tmp_path / "fail.flag"
    log = tmp_path / "tests-ran.log"
    script = tmp_path / "count.sh"
    script.write_text(f"#!/bin/sh\necho ran >> '{log}'\n[ ! -e '{flag}' ]\n", encoding="utf-8")
    script.chmod(0o755)
    root = worktree_project(tmp_path, setup=None, tests=str(script))
    data = ccpr_data_dir(root)
    (data / "recipes" / "skipper.md").write_text(RECIPE, encoding="utf-8")
    (data / "phases" / "buildit").mkdir()
    (data / "phases" / "buildit" / "manifest.md").write_text(PHASE, encoding="utf-8")
    (data / "phases" / "buildit" / "do-it.md").write_text(STEP, encoding="utf-8")
    config = root / "ccpr.config.yml"
    config.write_text(config.read_text(encoding="utf-8") + "skip_unchanged_commands:\n  - tests\n", encoding="utf-8")
    commit_all(root, "switch skipping on")
    _at_the_dod(root)
    flag.write_text("", encoding="utf-8")

    failed = run_ccpr(root, "gate", "--full", "--json")
    flag.unlink()
    result = run_ccpr(root, "gate", "--json")

    assert failed.returncode != 0
    assert result.returncode == 0, result.stdout + result.stderr
    _report, criterion = _dod_criterion(result)
    assert criterion["status"] == "pass"
    assert not criterion["detail"].startswith("skipped")
    assert len(log.read_text(encoding="utf-8").splitlines()) == 3
