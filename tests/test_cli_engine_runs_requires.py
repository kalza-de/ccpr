"""`ccpr runs start` and a recipe's `requires: [inbox-empty]`, through the real CLI."""

import json
import re

import yaml
from ccpr.schema.frontmatter import extract_frontmatter

from _cli_engine_test_helpers import SHIPPED_DATA_ROOT, ccpr_data_dir, commit_all, git, make_project, run_ccpr

RECIPE = """\
---
id: needs-empty-inbox
version: 1
title: Needs an empty inbox
summary: A recipe that starts only while the inbox is empty.
work_item:
  mode: none
requires:
  - inbox-empty
phases:
  - use: retro
---
# Needs an empty inbox
"""

FINDING = """\
---
timestamp: "2026-01-01T00:00:00+00:00"
source:
  agent: dev
kind: bug
severity: low
location: some/file.py:10
summary: a small finding outside the assignment
---
Details go here.
"""


def _project(tmp_path):
    project_root = make_project(tmp_path, source_root=SHIPPED_DATA_ROOT)
    (ccpr_data_dir(project_root) / "recipes" / "needs-empty-inbox.md").write_text(RECIPE, encoding="utf-8")
    return project_root


def _wait_in_incoming(project_root, name="finding.md"):
    path = project_root / ".ccpr-state" / "inbox" / "incoming" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(FINDING, encoding="utf-8")
    commit_all(project_root, "a finding waits")


def _open_an_entry(project_root):
    _wait_in_incoming(project_root)
    assert run_ccpr(project_root, "inbox", "ingest").returncode == 0


def _assert_nothing_written(project_root, head_before):
    assert not (project_root / ".ccpr-state" / "runs").exists()
    assert git(project_root, "rev-parse", "HEAD") == head_before
    assert git(project_root, "status", "--porcelain") == ""


def test_start_is_refused_with_an_open_entry_exit_1_and_nothing_written(tmp_path):
    project_root = _project(tmp_path)
    _open_an_entry(project_root)
    head = git(project_root, "rev-parse", "HEAD")

    result = run_ccpr(project_root, "runs", "start", "needs-empty-inbox")

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.startswith("ccpr runs: error: recipe 'needs-empty-inbox' starts only with an empty inbox")
    assert "1 open and 0 waiting in incoming/" in result.stderr
    _assert_nothing_written(project_root, head)


def test_start_is_refused_with_only_a_waiting_incoming_file_and_nothing_written(tmp_path):
    project_root = _project(tmp_path)
    _wait_in_incoming(project_root)
    head = git(project_root, "rev-parse", "HEAD")

    result = run_ccpr(project_root, "runs", "start", "needs-empty-inbox")

    assert result.returncode == 1
    assert "0 open and 1 waiting in incoming/" in result.stderr
    _assert_nothing_written(project_root, head)


def test_start_at_a_phase_is_refused_too(tmp_path):
    project_root = _project(tmp_path)
    _open_an_entry(project_root)
    head = git(project_root, "rev-parse", "HEAD")

    result = run_ccpr(project_root, "runs", "start", "needs-empty-inbox", "--at-phase", "retro", "--reason", "mid-flow")

    assert result.returncode == 1
    assert "starts only with an empty inbox" in result.stderr
    _assert_nothing_written(project_root, head)


def test_refusal_with_json_is_the_same_error_on_stderr_and_nothing_on_stdout(tmp_path):
    project_root = _project(tmp_path)
    _open_an_entry(project_root)

    result = run_ccpr(project_root, "runs", "start", "needs-empty-inbox", "--json")

    assert result.returncode == 1
    assert result.stdout == ""
    assert "starts only with an empty inbox" in result.stderr


def test_the_way_out_named_in_the_refusal_starts_inbox_triage(tmp_path):
    project_root = _project(tmp_path)
    _open_an_entry(project_root)
    refusal = run_ccpr(project_root, "runs", "start", "needs-empty-inbox")
    [command] = re.findall(r"`(ccpr runs start [^`]+)`", refusal.stderr)

    result = run_ccpr(project_root, *command.split()[1:], "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["recipe"] == "inbox-triage"


def test_start_proceeds_with_an_empty_inbox(tmp_path):
    project_root = _project(tmp_path)

    result = run_ccpr(project_root, "runs", "start", "needs-empty-inbox", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["recipe"] == "needs-empty-inbox"


def test_a_recipe_without_the_field_starts_despite_an_open_entry(tmp_path):
    project_root = _project(tmp_path)
    _open_an_entry(project_root)

    result = run_ccpr(project_root, "runs", "start", "inbox-triage")

    assert result.returncode == 0, result.stderr


def test_inbox_triage_declares_no_requires():
    text = (SHIPPED_DATA_ROOT / "recipes" / "inbox-triage.md").read_text(encoding="utf-8")

    assert "requires" not in yaml.safe_load(extract_frontmatter(text).text)


def test_a_malformed_entry_file_stops_the_start_like_it_fails_the_inbox_gate(tmp_path):
    project_root = _project(tmp_path)
    entries = project_root / ".ccpr-state" / "inbox" / "entries"
    entries.mkdir(parents=True)
    (entries / "abc.md").write_text("---\nkind: bug\n---\nbroken\n", encoding="utf-8")
    commit_all(project_root, "a malformed entry")
    head = git(project_root, "rev-parse", "HEAD")

    result = run_ccpr(project_root, "runs", "start", "needs-empty-inbox")

    assert result.returncode == 1
    assert "but found an invalid entry .ccpr-state/inbox/entries/abc.md" in result.stderr
    _assert_nothing_written(project_root, head)


def test_an_unreadable_last_seen_marker_stops_the_start_with_exit_1_and_nothing_written(tmp_path):
    project_root = _project(tmp_path)
    marker = project_root / ".git" / "ccpr" / "inbox-last-seen"
    marker.parent.mkdir(parents=True)
    marker.write_text("garbage", encoding="utf-8")
    head = git(project_root, "rev-parse", "HEAD")

    result = run_ccpr(project_root, "runs", "start", "needs-empty-inbox")

    assert result.returncode == 1
    assert result.stderr.startswith("ccpr runs: error: last-seen marker: ")
    _assert_nothing_written(project_root, head)


def test_the_refusal_message_in_the_handbook_is_the_one_the_cli_prints(tmp_path):
    project_root = _project(tmp_path)
    (ccpr_data_dir(project_root) / "recipes" / "backlog-review.md").write_text(
        RECIPE.replace("needs-empty-inbox", "backlog-review"), encoding="utf-8"
    )
    _open_an_entry(project_root)
    page = (SHIPPED_DATA_ROOT.parent.parent.parent / "docs" / "handbook" / "recipes" / "backlog-review.md").read_text(
        encoding="utf-8"
    )
    [printed_in_page] = [line for line in page.splitlines() if line.startswith("ccpr runs: error: ")]

    refusal = run_ccpr(project_root, "runs", "start", "backlog-review")

    assert refusal.stderr.strip() == printed_in_page


def test_runs_start_has_no_flag_that_overrides_the_inbox_check(tmp_path):
    project_root = _project(tmp_path)

    flags = set(re.findall(r"--[a-z-]+", run_ccpr(project_root, "runs", "start", "--help").stdout))

    assert flags == {
        "--help",
        "--project",
        "--run",
        "--json",
        "--work-item",
        "--milestone",
        "--at-phase",
        "--iteration",
        "--reason",
    }
