"""`ccpr hook <name>`: the hook entry points (`ccpr.hooks.entrypoints`), run in
process. The generated shell commands that call them are tested in
tests/test_hook_command_shell.py.
"""

import io
import json
import sys
from pathlib import Path

import pytest

from ccpr.hooknames import HOOK_KINDS
from ccpr.hooks import entrypoints

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _engine_test_helpers import init_repo  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent

GUARDS = sorted(name for name, kind in HOOK_KINDS.items() if kind == "guard")
CONTEXT_HOOKS = sorted(name for name, kind in HOOK_KINDS.items() if kind == "context")

# The function each hook calls to produce its verdict or text; a test replaces it
# by one that raises.
LOGIC = {
    "team-guard": "team_decide",
    "session-start": "build_session_start_context",
    "prompt-status": "build_prompt_status_line",
    "subagent-start": "build_subagent_start_context",
}


def _payload(**extra):
    return json.dumps({"session_id": "sess-1", "tool_name": "Agent", "hook_event_name": "X", **extra})


def _run(monkeypatch, name, stdin_text, *extra_args):
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin_text))
    return entrypoints.run([name, *extra_args], REPO_ROOT)


def _boom(*args, **kwargs):
    raise RuntimeError("boom")


def test_every_known_hook_name_has_an_entry_point_and_the_logic_table_is_complete():
    assert set(entrypoints.ENTRY_POINTS) == set(HOOK_KINDS)
    assert set(LOGIC) == set(HOOK_KINDS)


@pytest.mark.parametrize("argv", [[], ["no-such-hook"], ["team-guard", "extra"], ["--bogus"]])
def test_own_usage_errors_exit_1_never_2_and_say_what_is_wrong(argv, capsys):
    code = entrypoints.run(argv, REPO_ROOT)

    err = capsys.readouterr().err
    assert code == 1
    assert "ccpr hook: error:" in err
    assert "usage:" not in err
    assert len(err.splitlines()) == 1


def test_unknown_hook_name_lists_the_known_ones(capsys):
    entrypoints.run(["no-such-hook"], REPO_ROOT)

    err = capsys.readouterr().err
    assert "no-such-hook" in err
    for name in HOOK_KINDS:
        assert name in err


@pytest.mark.parametrize("name", GUARDS)
def test_guard_fails_closed_when_data_root_fails(name, monkeypatch, capsys):
    monkeypatch.setattr(entrypoints, "data_root", _boom)

    code = _run(monkeypatch, name, _payload())

    assert code == 2
    assert "failed closed" in capsys.readouterr().err


@pytest.mark.parametrize("name", GUARDS)
def test_guard_fails_closed_when_the_guard_raises(name, monkeypatch, capsys):
    monkeypatch.setattr(entrypoints, LOGIC[name], _boom)

    code = _run(monkeypatch, name, _payload())

    assert code == 2
    assert "failed closed" in capsys.readouterr().err


@pytest.mark.parametrize("name", GUARDS)
@pytest.mark.parametrize("stdin_text", ["", "not json", "[]"])
def test_guard_fails_closed_on_broken_input(name, stdin_text, monkeypatch, capsys):
    code = _run(monkeypatch, name, stdin_text)

    assert code == 2
    assert "failed closed" in capsys.readouterr().err


@pytest.mark.parametrize("name", CONTEXT_HOOKS)
def test_context_hook_never_blocks_when_data_root_fails(name, monkeypatch, capsys):
    monkeypatch.setattr(entrypoints, "data_root", _boom)

    code = _run(monkeypatch, name, _payload())

    assert code == 0
    captured = capsys.readouterr()
    assert "unavailable" in captured.out + captured.err


@pytest.mark.parametrize("name", CONTEXT_HOOKS)
def test_context_hook_never_blocks_when_its_logic_raises(name, monkeypatch, capsys):
    monkeypatch.setattr(entrypoints, LOGIC[name], _boom)

    code = _run(monkeypatch, name, _payload())

    assert code == 0
    captured = capsys.readouterr()
    assert "unavailable" in captured.out + captured.err


@pytest.mark.parametrize("name", CONTEXT_HOOKS)
@pytest.mark.parametrize("stdin_text", ["", "not json"])
def test_context_hook_never_blocks_on_broken_input(name, stdin_text, monkeypatch):
    assert _run(monkeypatch, name, stdin_text) == 0


def test_subagent_start_reports_its_failure_on_stderr_and_keeps_stdout_empty(monkeypatch, capsys):
    code = _run(monkeypatch, "subagent-start", "")

    assert code == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "[ccpr] subagent_start unavailable" in captured.err


def test_session_start_failure_goes_to_stdout_as_context(monkeypatch, capsys):
    _run(monkeypatch, "session-start", "")

    assert "[ccpr] session_start unavailable" in capsys.readouterr().out


def test_session_start_prints_the_brief_and_the_self_test_failures_as_context(tmp_path, monkeypatch, capsys):
    project = tmp_path / "project"
    init_repo(project)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))

    code = _run(monkeypatch, "session-start", _payload())

    out = capsys.readouterr().out
    assert code == 0
    assert "orchestrator" in out.lower()
    assert "self-test: settings-file" in out


def test_a_failing_drift_check_does_not_drop_the_brief_line(tmp_path, monkeypatch, capsys):
    project = tmp_path / "project"
    init_repo(project)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))
    monkeypatch.setattr("ccpr.hooks.context.ccpr_drift_line", _boom)

    code = _run(monkeypatch, "session-start", _payload())

    out = capsys.readouterr().out
    assert code == 0
    assert "ccpr drift unavailable: boom" in out
    assert "orchestrator" in out.lower()


def test_session_start_takes_the_ccpr_root_from_the_cli_module(monkeypatch):
    seen = {}

    def fake_build(payload, *, ccpr_root, data_root, env):
        seen["ccpr_root"] = ccpr_root
        return "ctx"

    monkeypatch.setattr(entrypoints, "build_session_start_context", fake_build)

    _run(monkeypatch, "session-start", _payload())

    assert seen["ccpr_root"] == REPO_ROOT


def test_ccpr_hook_dispatches_to_the_entry_point_with_the_cli_repo_root(monkeypatch):
    from ccpr import cli

    seen = {}
    monkeypatch.setattr(entrypoints, "run", lambda argv, ccpr_root: seen.update(argv=argv, root=ccpr_root) or 0)

    assert cli.main(["hook", "team-guard"]) == 0
    assert seen == {"argv": ["team-guard"], "root": cli.REPO_ROOT}


def test_ccpr_hook_with_an_unknown_name_exits_1_through_the_real_cli(capsys):
    from ccpr import cli

    assert cli.main(["hook", "no-such-hook"]) == 1
    assert "no-such-hook" in capsys.readouterr().err
