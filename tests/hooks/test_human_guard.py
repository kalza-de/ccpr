"""Entry-script-level tests for hooks/human_guard.py.

Runs the real entry script as a subprocess (see tests/hooks/helpers.py). See
tests/test_hook_human.py for the pure `ccpr.hooks.human.decide()` matrix; this
module only proves the entry script wires that logic to stdin and exit codes.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import run_guard_case  # noqa: E402

GUARD_COVERAGE = {
    "entry_script": "human_guard.py",
    "cases": {"allowed", "forbidden", "broken_input"},
}


def _payload(command, *, tool_name="Bash"):
    return json.dumps(
        {
            "session_id": "sess-1",
            "hook_event_name": "PreToolUse",
            "tool_name": tool_name,
            "tool_input": {"command": command},
        }
    )


def _run(payload_text, tmp_path):
    env = dict(os.environ)
    env["CLAUDE_PROJECT_DIR"] = str(tmp_path)
    return run_guard_case("human_guard.py", payload_text, env=env)


def test_a_command_that_is_not_human_only_is_allowed(tmp_path):
    result = _run(_payload("ccpr status"), tmp_path)

    assert result.returncode == 0, result.stderr
    assert "no human-only action" in result.stdout


def test_a_decision_through_a_path_with_an_env_prefix_asks_the_human(tmp_path):
    result = _run(_payload("FOO=1 .ccpr/bin/ccpr decide gate-1 retry"), tmp_path)

    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)["hookSpecificOutput"]
    assert output["hookEventName"] == "PreToolUse"
    assert output["permissionDecision"] == "ask"
    assert "human" in output["permissionDecisionReason"]


def test_judging_with_no_bound_run_asks_the_human(tmp_path):
    result = _run(_payload("ccpr gate --judge 'exit[0]=pass'"), tmp_path)

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_a_decision_in_a_mode_that_cannot_prompt_is_denied_with_exit_two(tmp_path):
    body = json.loads(_payload("ccpr decide gate-1 retry"))
    body["permission_mode"] = "bypassPermissions"

    result = _run(json.dumps(body), tmp_path)

    assert result.returncode == 2
    assert "bypassPermissions" in result.stderr
    assert result.stdout == ""


def test_a_bash_call_without_a_command_is_denied_with_exit_two(tmp_path):
    result = _run(_payload(""), tmp_path)

    assert result.returncode == 2
    assert "tool_input.command" in result.stderr


def test_broken_input_fails_closed_with_exit_two():
    for stdin_text in ["", "not json", '{"tool_name": 5}']:
        result = run_guard_case("human_guard.py", stdin_text, env=dict(os.environ))

        assert result.returncode == 2, f"stdin={stdin_text!r} did not fail closed"
        assert "failed closed" in result.stderr
