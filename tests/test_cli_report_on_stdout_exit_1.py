"""Commands whose result is a report on stdout exit `1` without an `error:` line
on stderr (docs/handbook/commands.md, paragraph on the stderr forms).

Each case runs through `ccpr.cli.main` in a throwaway project that is also the
working directory.
"""

import json
import shlex
import sys
from pathlib import Path

from ccpr import cli

from _cli_engine_test_helpers import DEFAULT_CONFIG, ccpr_data_dir, git, init_repo, make_project, use_copy_data

FAKE_CLAUDE = Path(__file__).resolve().parent / "_fake_claude.py"


def _assert_report_on_stdout_without_error_line(captured, report_text):
    assert report_text in captured.out
    assert ": error:" not in captured.err


def test_a_gate_that_records_a_failed_verdict_exits_1_with_the_report_on_stdout(tmp_path, monkeypatch, capsys):
    project_root = make_project(tmp_path, config=DEFAULT_CONFIG.replace('tests: "true"', 'tests: "false"'))
    monkeypatch.chdir(project_root)
    use_copy_data(monkeypatch, project_root)
    monkeypatch.setenv("CCPR_SESSION_ID", "failed-gate-session")
    manifest = ccpr_data_dir(project_root) / "phases" / "triage" / "manifest.md"
    manifest.write_text(
        manifest.read_text(encoding="utf-8").replace(
            'type: manual\n    check: "the outcome is clear"', "type: command\n    run: tests"
        ),
        encoding="utf-8",
    )
    assert cli.main(["runs", "start", "bugfix"]) == 0
    assert cli.main(["step", "done", "investigate"]) == 0
    assert cli.main(["outcome", "bug"]) == 0
    capsys.readouterr()

    exit_code = cli.main(["gate", "--json"])

    captured = capsys.readouterr()
    assert exit_code == 1
    _assert_report_on_stdout_without_error_line(captured, '"verdict": "failed"')


def test_check_with_findings_exits_1_with_the_report_on_stdout(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "data_root", lambda: tmp_path / "no-packaged-data")
    root = init_repo(tmp_path / "project").resolve()
    monkeypatch.chdir(root)
    items = root / ".ccpr-state" / "workitems"
    items.mkdir(parents=True)
    (items / "wi-b2c3d4.md").write_text(
        "---\nid: wi-b2c3d4\ntitle: Demo\ntype: task\nstate: open\npriority: medium\nparent: wi-000000\n---\nBody.\n",
        encoding="utf-8",
    )

    exit_code = cli.main(["check"])

    captured = capsys.readouterr()
    assert exit_code == 1
    _assert_report_on_stdout_without_error_line(captured, "wi-000000")


def test_inbox_ingest_with_rejected_files_exits_1_with_the_report_on_stdout(tmp_path, monkeypatch, capsys):
    project_root = make_project(tmp_path)
    monkeypatch.chdir(project_root)
    incoming = project_root / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True)
    (incoming / "bad.md").write_text("---\nkind: bug\n---\nbad\n", encoding="utf-8")

    exit_code = cli.main(["inbox", "ingest"])

    captured = capsys.readouterr()
    assert exit_code == 1
    _assert_report_on_stdout_without_error_line(captured, "bad.md: rejected")


def test_a_failed_sprint_run_exits_1_with_the_report_on_stdout(tmp_path, monkeypatch, capsys):
    project_root = make_project(tmp_path)
    state = project_root / ".ccpr-state"
    state.mkdir()
    (state / ".gitignore").write_text("*.lock\n*.tmp\n", encoding="utf-8")
    git(project_root, "add", ".ccpr-state/.gitignore")
    git(project_root, "commit", "-q", "-m", "ignore ccpr locks")
    monkeypatch.chdir(project_root)
    use_copy_data(monkeypatch, project_root)
    monkeypatch.setenv("CCPR_SESSION_ID", "failed-sprint-run-session")
    wrapper = tmp_path / "fake-claude"
    wrapper.write_text(
        f'#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(FAKE_CLAUDE))} "$@"\n', encoding="utf-8"
    )
    wrapper.chmod(0o755)
    monkeypatch.setenv("CCPR_CLAUDE_BIN", str(wrapper))
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(tmp_path / "claude-calls.jsonl"))
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", json.dumps({"final": []}))
    assert cli.main(["runs", "start", "unattended-loop"]) == 0
    assert cli.main(["sprint", "start"]) == 0
    capsys.readouterr()

    exit_code = cli.main(["sprint", "run"])

    captured = capsys.readouterr()
    assert exit_code == 1
    _assert_report_on_stdout_without_error_line(captured, "is not done after the closing session")
