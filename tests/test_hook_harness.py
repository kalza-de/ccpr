"""Unit tests for the fail-closed hook harness (`ccpr.hooks.harness`).

These exercise `run_guard()` directly against fake `decide()` callables
to cover its fail-closed contract without spawning a subprocess per
case. Subprocess-level coverage of a real, on-disk guard entry script
lives under tests/hooks/ (see tests/hooks/helpers.py) plus the
ImportError case below, which needs a real broken entry script on
disk to prove the wrapper pattern documented in
scripts/ccpr/hooks/harness.py actually holds.
"""

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ccpr.hooks.harness import Decision, run_guard
from ccpr.hooks.payload import UnsafeSessionId, sanitize_session_id

REPO_ROOT = Path(__file__).resolve().parent.parent
BROKEN_IMPORT_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "hooks" / "broken_import_guard.py"


def _stdin(obj_or_text):
    text = obj_or_text if isinstance(obj_or_text, str) else json.dumps(obj_or_text)
    return io.StringIO(text)


def test_valid_allow_exits_zero():
    exit_code = run_guard(
        lambda payload: Decision.allow("ok"),
        name="fake",
        stdin=_stdin({"session_id": "abc"}),
        stderr=io.StringIO(),
    )

    assert exit_code == 0


def test_valid_block_exits_two_with_reason_on_stderr():
    stderr = io.StringIO()

    exit_code = run_guard(
        lambda payload: Decision.block("nope"),
        name="fake",
        stdin=_stdin({"session_id": "abc"}),
        stderr=stderr,
    )

    assert exit_code == 2
    assert "nope" in stderr.getvalue()


def test_exception_inside_decide_fails_closed():
    def decide(payload):
        raise RuntimeError("boom")

    stderr = io.StringIO()
    exit_code = run_guard(decide, name="fake", stdin=_stdin({}), stderr=stderr)

    assert exit_code == 2
    assert "failed closed" in stderr.getvalue()
    assert "boom" in stderr.getvalue()


def test_decide_returning_non_decision_fails_closed():
    stderr = io.StringIO()

    exit_code = run_guard(
        lambda payload: "allow",  # wrong type: not a Decision instance
        name="fake",
        stdin=_stdin({}),
        stderr=stderr,
    )

    assert exit_code == 2
    assert "failed closed" in stderr.getvalue()


def test_empty_stdin_fails_closed():
    stderr = io.StringIO()

    exit_code = run_guard(
        lambda payload: Decision.allow(), name="fake", stdin=_stdin(""), stderr=stderr
    )

    assert exit_code == 2
    assert "failed closed" in stderr.getvalue()


def test_invalid_json_fails_closed():
    stderr = io.StringIO()

    exit_code = run_guard(
        lambda payload: Decision.allow(), name="fake", stdin=_stdin("not json"), stderr=stderr
    )

    assert exit_code == 2
    assert "failed closed" in stderr.getvalue()


def test_non_object_json_fails_closed():
    stderr = io.StringIO()

    exit_code = run_guard(
        lambda payload: Decision.allow(), name="fake", stdin=_stdin("[1, 2, 3]"), stderr=stderr
    )

    assert exit_code == 2
    assert "failed closed" in stderr.getvalue()


def test_missing_required_field_fails_closed():
    stderr = io.StringIO()

    exit_code = run_guard(
        lambda payload: Decision.allow(),
        name="fake",
        required_fields={"tool_name": str},
        stdin=_stdin({"session_id": "abc"}),
        stderr=stderr,
    )

    assert exit_code == 2
    assert "tool_name" in stderr.getvalue()


def test_wrong_typed_required_field_fails_closed():
    stderr = io.StringIO()

    exit_code = run_guard(
        lambda payload: Decision.allow(),
        name="fake",
        required_fields={"tool_name": str},
        stdin=_stdin({"tool_name": 5}),
        stderr=stderr,
    )

    assert exit_code == 2
    assert "tool_name" in stderr.getvalue()


def test_block_with_empty_reason_is_rejected_at_construction():
    with pytest.raises(ValueError):
        Decision.block("")


def test_import_error_in_entry_script_still_exits_two():
    # Proves the documented entry-script wrapper pattern: even when a
    # guard's own package import fails outright, the process must
    # still exit 2, never fall through to a bare crash (exit 1),
    # which Claude Code treats as non-blocking (the tool call would
    # go through).
    result = subprocess.run(
        [sys.executable, str(BROKEN_IMPORT_FIXTURE)],
        input="{}",
        capture_output=True,
        text=True,
    )

    assert result.returncode == 2
    assert "failed closed" in result.stderr


@pytest.mark.parametrize(
    "unsafe",
    ["", "..", "../etc/passwd", "a/b", "a\\b", "a b", "x" * 200, "sess\x00id", "sess\nid"],
)
def test_sanitize_session_id_rejects_unsafe_tokens(unsafe):
    with pytest.raises(UnsafeSessionId):
        sanitize_session_id(unsafe)


def test_sanitize_session_id_accepts_a_safe_token():
    assert sanitize_session_id("abc-123_XYZ") == "abc-123_XYZ"


def test_unsafe_session_id_inside_decide_fails_closed():
    def decide(payload):
        sanitize_session_id(payload["session_id"])
        return Decision.allow("safe")

    stderr = io.StringIO()
    exit_code = run_guard(
        decide, name="fake", stdin=_stdin({"session_id": "../etc"}), stderr=stderr
    )

    assert exit_code == 2
    assert "failed closed" in stderr.getvalue()
