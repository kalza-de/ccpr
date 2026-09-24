"""Tests for hooks/example_guard.py.

This is the reference instance of the per-guard test template
described in tests/hooks/helpers.py: three subprocess-driven cases
(allowed, forbidden, broken_input) against the guard's real entry
script, each asserting a positive marker specific to the branch it
exercises. example_guard.py itself is a fixture guard (see its module
docstring) -- not a production guard -- that exists to give this
template and the coverage meta-test something real to run against.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import run_guard_case  # noqa: E402

GUARD_COVERAGE = {
    "entry_script": "example_guard.py",
    "cases": {"allowed", "forbidden", "broken_input"},
}


def _payload(**overrides):
    base = {
        "session_id": "abc123",
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": "echo hi"},
    }
    base.update(overrides)
    return json.dumps(base)


def test_allowed_command_exits_zero_and_ran_the_allow_branch():
    result = run_guard_case("example_guard.py", _payload())

    assert result.returncode == 0
    # Positive marker: decide() actually ran and reached its allow
    # branch with this specific reason, not just "didn't block".
    assert "does not match the blocked pattern" in result.stdout


def test_forbidden_command_is_blocked_with_exit_two():
    result = run_guard_case(
        "example_guard.py",
        _payload(tool_input={"command": "rm -rf /"}),
    )

    assert result.returncode == 2
    assert "rm -rf /" in result.stderr


def test_non_bash_tool_call_is_allowed():
    result = run_guard_case("example_guard.py", _payload(tool_name="Read", tool_input={}))

    assert result.returncode == 0
    assert "not a Bash call" in result.stdout


def test_broken_input_fails_closed_with_exit_two():
    broken_inputs = ["", "not json", '{"tool_name": 5}']

    for stdin_text in broken_inputs:
        result = run_guard_case("example_guard.py", stdin_text)

        assert result.returncode == 2, f"stdin={stdin_text!r} did not fail closed"
        assert "failed closed" in result.stderr
