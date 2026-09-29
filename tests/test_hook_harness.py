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

from ccpr.hooks.harness import (
    DEFAULT_DEADLINE_SECONDS,
    REGISTERED_HOOK_TIMEOUT_SECONDS,
    Decision,
    run_guard,
)
from ccpr.hooks.payload import UnsafeSessionId, sanitize_session_id

REPO_ROOT = Path(__file__).resolve().parent.parent
BROKEN_IMPORT_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "hooks" / "broken_import_guard.py"


def _stdin(obj_or_text):
    text = obj_or_text if isinstance(obj_or_text, str) else json.dumps(obj_or_text)
    return io.StringIO(text)


def test_valid_allow_exits_zero():
    stdout = io.StringIO()

    exit_code = run_guard(
        lambda payload: Decision.allow("ok"),
        name="fake",
        stdin=_stdin({"session_id": "abc"}),
        stdout=stdout,
        stderr=io.StringIO(),
    )

    assert exit_code == 0
    assert "ok" in stdout.getvalue()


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


def test_block_with_empty_reason_is_rejected_via_direct_construction_too():
    # The invariant must hold regardless of entry point: Decision is a
    # public dataclass, so constructing it directly (not through the
    # block() classmethod) must not be a way to bypass the same rule.
    with pytest.raises(ValueError):
        Decision(allowed=False, reason="")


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


def test_sanitize_session_id_accepts_exactly_the_max_length():
    token = "a" * 128  # MAX_SESSION_ID_LENGTH
    assert sanitize_session_id(token) == token


def test_sanitize_session_id_rejects_one_over_the_max_length():
    with pytest.raises(UnsafeSessionId):
        sanitize_session_id("a" * 129)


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


@pytest.mark.parametrize("code", [0, 1, None])
def test_sys_exit_inside_decide_fails_closed(code):
    # SystemExit (raised by sys.exit(), argparse.error(), a vendored
    # CLI-style dependency, ...) is a BaseException, not an Exception
    # -- a plain `except Exception` catch-all lets it escape run_guard
    # entirely and sets the *real* process exit code, silently
    # reopening the exact fail-open trap (a bare exit 1, or even an
    # explicit exit 0) this harness exists to close.
    def decide(payload):
        sys.exit(code)

    stderr = io.StringIO()
    exit_code = run_guard(decide, name="fake", stdin=_stdin({}), stderr=stderr)

    assert exit_code == 2
    assert "failed closed" in stderr.getvalue()


def test_keyboard_interrupt_inside_decide_fails_closed():
    # KeyboardInterrupt is also a BaseException. For a security gate,
    # an interrupted decision must still fail closed rather than let
    # the guarded action through.
    def decide(payload):
        raise KeyboardInterrupt()

    stderr = io.StringIO()
    exit_code = run_guard(decide, name="fake", stdin=_stdin({}), stderr=stderr)

    assert exit_code == 2
    assert "failed closed" in stderr.getvalue()


def test_bool_value_is_rejected_for_an_int_required_field():
    # isinstance(True, int) is True in Python -- without a special
    # case, a caller sending `"trust_level": true` would silently
    # satisfy a `{"trust_level": int}` shape check and hand decide()
    # a bool where a real int was declared.
    stderr = io.StringIO()

    exit_code = run_guard(
        lambda payload: Decision.allow(),
        name="fake",
        required_fields={"trust_level": int},
        stdin=_stdin({"trust_level": True}),
        stderr=stderr,
    )

    assert exit_code == 2
    assert "trust_level" in stderr.getvalue()


def test_int_value_is_still_accepted_for_an_int_required_field():
    exit_code = run_guard(
        lambda payload: Decision.allow(),
        name="fake",
        required_fields={"trust_level": int},
        stdin=_stdin({"trust_level": 3}),
        stderr=io.StringIO(),
    )

    assert exit_code == 0


def test_oversized_payload_fails_closed():
    # A conservative size cap bounds memory use against a large
    # payload; it does not bound wall-clock time (an indefinitely
    # slow/stalled stdin write is a documented, accepted limitation --
    # see the harness module docstring).
    stderr = io.StringIO()

    exit_code = run_guard(
        lambda payload: Decision.allow(),
        name="fake",
        stdin=_stdin(json.dumps({"padding": "x" * 100})),
        stderr=stderr,
        max_payload_bytes=10,
    )

    assert exit_code == 2
    assert "failed closed" in stderr.getvalue()


def test_payload_within_the_size_cap_is_accepted():
    exit_code = run_guard(
        lambda payload: Decision.allow(),
        name="fake",
        stdin=_stdin({"a": 1}),
        stderr=io.StringIO(),
        max_payload_bytes=1000,
    )

    assert exit_code == 0


class _RaisingStream:
    """A stream whose write() always raises -- simulates a closed
    pipe (BrokenPipeError) or an encoding failure (UnicodeEncodeError
    from a reason string containing a lone surrogate, which json.loads
    can produce from a "\\ud800"-style escape). run_guard()'s own
    print() calls must never let this propagate out uncaught: that
    would default to the interpreter's exit code 1, the exact
    fail-open trap this harness exists to close.
    """

    def write(self, _text):
        raise BrokenPipeError("simulated closed pipe")

    def flush(self):
        pass


def test_broken_stdout_on_the_allow_path_still_fails_closed():
    # If the positive-marker print() itself can't be delivered, this
    # harness prefers the conservative outcome (fail closed) over
    # silently returning 0 without confirmation the message went out.
    exit_code = run_guard(
        lambda payload: Decision.allow("ok"),
        name="fake",
        stdin=_stdin({}),
        stdout=_RaisingStream(),
        stderr=io.StringIO(),
    )

    assert exit_code == 2


def test_broken_stderr_on_the_block_path_still_returns_two():
    exit_code = run_guard(
        lambda payload: Decision.block("nope"),
        name="fake",
        stdin=_stdin({}),
        stderr=_RaisingStream(),
    )

    assert exit_code == 2


def test_broken_stderr_while_reporting_an_exception_still_returns_two():
    def decide(payload):
        raise RuntimeError("boom")

    exit_code = run_guard(decide, name="fake", stdin=_stdin({}), stderr=_RaisingStream())

    assert exit_code == 2


def test_lone_surrogate_in_block_reason_still_fails_closed_with_exit_two():
    # A lone surrogate is valid inside a Python str (json.loads can
    # produce one from a "\ud800" escape) but raises UnicodeEncodeError
    # when written to a real text stream under the default strict
    # error handler.
    exit_code = run_guard(
        lambda payload: Decision.block("bad: \ud800"),
        name="fake",
        stdin=_stdin({}),
    )

    assert exit_code == 2


def test_registered_hook_timeout_is_comfortably_above_the_default_deadline():
    # REGISTERED_HOOK_TIMEOUT_SECONDS's own module comment relies on
    # this ordering ("so this harness's own deadline is always what
    # fires first"); nothing else enforces it, so lock it down here
    # rather than let the two constants silently drift apart.
    assert REGISTERED_HOOK_TIMEOUT_SECONDS > DEFAULT_DEADLINE_SECONDS


def test_ask_prints_the_permission_decision_json_and_exits_zero():
    stdout = io.StringIO()
    stderr = io.StringIO()

    exit_code = run_guard(
        lambda payload: Decision.ask("a human must confirm"),
        name="fake",
        stdin=_stdin({"session_id": "abc"}),
        stdout=stdout,
        stderr=stderr,
    )

    assert exit_code == 0
    assert json.loads(stdout.getvalue()) == {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": "a human must confirm",
        }
    }
    assert stderr.getvalue() == ""


def test_ask_needs_a_reason():
    with pytest.raises(ValueError):
        Decision.ask("")


def test_ask_is_not_an_allow():
    assert not Decision.ask("x").allowed


def test_a_failing_ask_report_still_exits_two():
    class BrokenStdout:
        def write(self, text):
            raise OSError("closed pipe")

        def flush(self):
            raise OSError("closed pipe")

    exit_code = run_guard(
        lambda payload: Decision.ask("x"),
        name="fake",
        stdin=_stdin({"session_id": "abc"}),
        stdout=BrokenStdout(),
        stderr=io.StringIO(),
    )

    assert exit_code == 2


def test_an_error_after_choosing_ask_is_still_a_block():
    def decide(payload):
        raise RuntimeError("boom")

    stdout = io.StringIO()

    exit_code = run_guard(
        decide, name="fake", stdin=_stdin({"session_id": "abc"}), stdout=stdout, stderr=io.StringIO()
    )

    assert exit_code == 2
    assert stdout.getvalue() == ""
