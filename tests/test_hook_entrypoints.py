"""`ccpr hook <name>`: the hook entry points (`ccpr.hooks.entrypoints`), run in
process. The generated shell commands that call them are tested in
tests/test_hook_command_shell.py.
"""

import io
import json
import os
import sys
from pathlib import Path

import pytest

from ccpr.hooknames import HOOK_KINDS
from ccpr.hooks import entrypoints
from ccpr.hooks.context import build_session_start_context
from ccpr.paths import data_root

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
    return entrypoints.run([name, *extra_args])


def _boom(*args, **kwargs):
    raise RuntimeError("boom")


def test_every_known_hook_name_has_an_entry_point_and_the_logic_table_is_complete():
    assert set(entrypoints.ENTRY_POINTS) == set(HOOK_KINDS)
    assert set(LOGIC) == set(HOOK_KINDS)


@pytest.mark.parametrize("argv", [[], ["no-such-hook"], ["team-guard", "extra"], ["--bogus"]])
def test_own_usage_errors_exit_1_never_2_and_say_what_is_wrong(argv, capsys):
    code = entrypoints.run(argv)

    err = capsys.readouterr().err
    assert code == 1
    assert "ccpr hook: error:" in err
    assert "usage:" not in err
    assert len(err.splitlines()) == 1


def test_unknown_hook_name_lists_the_known_ones(capsys):
    entrypoints.run(["no-such-hook"])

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


def test_session_start_failure_is_one_json_object_with_system_message_and_context(monkeypatch, capsys):
    code = _run(monkeypatch, "session-start", "")

    obj = json.loads(capsys.readouterr().out)
    assert code == 0
    assert obj["systemMessage"].startswith("[ccpr] session_start unavailable")
    assert obj["hookSpecificOutput"] == {
        "hookEventName": "SessionStart",
        "additionalContext": obj["systemMessage"],
    }


def test_session_start_hook_command_with_failing_checks_keeps_the_brief(tmp_path, monkeypatch, capsys):
    project = init_repo(tmp_path / ("nested-directory-" * 6) / "project")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))

    code = _run(monkeypatch, "session-start", _payload())

    obj = json.loads(capsys.readouterr().out)
    additional_context = obj["hookSpecificOutput"]["additionalContext"]
    assert code == 0
    assert len(additional_context) <= 9000
    assert (data_root() / "orchestrator" / "BRIEF.md").read_text(encoding="utf-8").strip() in additional_context
    system_lines = obj["systemMessage"].split("\n")
    assert len([line for line in system_lines if line.startswith("self-test: ") and " checks failed," not in line]) == 5
    assert any(line.startswith("self-test: 16 checks failed, 5 shown -- run `ccpr init`") for line in system_lines)


def test_session_start_shows_the_user_the_self_test_failures_and_keeps_the_brief_in_context(
    tmp_path, monkeypatch, capsys
):
    project = tmp_path / "project"
    init_repo(project)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))

    code = _run(monkeypatch, "session-start", _payload())

    obj = json.loads(capsys.readouterr().out)
    context = obj["hookSpecificOutput"]["additionalContext"]
    assert code == 0
    assert "orchestrator" in context.lower()
    assert "self-test: agent-copy:" in context
    assert any(line.startswith("self-test: agent-copy:") for line in obj["systemMessage"].split("\n"))
    assert "orchestrator" not in obj["systemMessage"].lower()


def test_prompt_status_stays_plain_text_without_a_json_envelope(monkeypatch, capsys):
    _run(monkeypatch, "prompt-status", "")

    out = capsys.readouterr().out
    assert out.startswith("[ccpr] prompt_status unavailable")
    assert not out.lstrip().startswith("{")


def test_ccpr_hook_dispatches_to_the_entry_point(monkeypatch):
    from ccpr import cli

    seen = {}
    monkeypatch.setattr(entrypoints, "run", lambda argv: seen.update(argv=argv) or 0)

    assert cli.main(["hook", "team-guard"]) == 0
    assert seen == {"argv": ["team-guard"]}


def test_ccpr_hook_with_an_unknown_name_exits_1_through_the_real_cli(capsys):
    from ccpr import cli

    assert cli.main(["hook", "no-such-hook"]) == 1
    assert "no-such-hook" in capsys.readouterr().err


def test_session_start_without_brief_problem_or_self_test_failure_has_no_system_message_and_the_full_context(
    tmp_path, monkeypatch, capsys
):
    project = tmp_path / "project"
    init_repo(project)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))
    monkeypatch.setattr("ccpr.hooks.context.self_test_warning_lines", lambda project_root, root: [])
    payload = _payload()
    expected = build_session_start_context(json.loads(payload), data_root=data_root(), env=os.environ)
    assert expected.user_lines == ()

    code = _run(monkeypatch, "session-start", payload)

    obj = json.loads(capsys.readouterr().out)
    assert code == 0
    assert "systemMessage" not in obj
    assert obj["hookSpecificOutput"] == {"hookEventName": "SessionStart", "additionalContext": expected.text}


def test_session_start_with_the_brief_missing_tells_the_user_and_keeps_the_other_sections_in_context(
    tmp_path, monkeypatch, capsys
):
    project = tmp_path / "project"
    init_repo(project)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))
    monkeypatch.setattr("ccpr.hooks.context.self_test_warning_lines", lambda project_root, root: [])
    empty_data_root = tmp_path / "data"
    empty_data_root.mkdir()
    monkeypatch.setattr(entrypoints, "data_root", lambda: empty_data_root)

    code = _run(monkeypatch, "session-start", _payload())

    obj = json.loads(capsys.readouterr().out)
    context = obj["hookSpecificOutput"]["additionalContext"]
    assert code == 0
    assert obj["systemMessage"].startswith("orchestrator brief unavailable:")
    assert "the ccpr installation is incomplete" in obj["systemMessage"]
    assert context.endswith(obj["systemMessage"])
    assert context.startswith("No ccpr.config.yml found")
    assert "No ccpr.config.yml found" not in obj["systemMessage"]
