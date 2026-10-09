"""Fail-closed execution harness for Claude Code hook guards.

Why it exists: a hook that crashes exits 1, and a `command` hook that times
out, are both non-blocking on `PreToolUse`; only exit code 2 blocks
unconditionally (verified against https://code.claude.com/docs/en/hooks).
Layers and reasoning: docs/adr/0001-write-protection-layers.md.

A guard is a pure `decide(payload) -> Decision`. `run_guard()` owns
everything untrusted and must never raise: bad, empty or oversized stdin, a
missing/wrong-typed required field, an exception from `decide()` (including
`SystemExit`/`KeyboardInterrupt`, hence `BaseException`), or a non-`Decision`
return value all become exit 2 with `ccpr guard <name> failed closed: <reason>`
on stderr. Allow and block use the exit-code protocol alone.

Wall-clock deadline: covers stdin reading, `decide()` and reporting; on expiry
it writes a message to stderr and ends the process with `os._exit(2)`. The
mechanism and its race handling live in `ccpr.hooks._watchdog`.

Limitations:
- A single non-yielding C-level call in `decide()` (catastrophic regex
  backtracking on attacker-influenced input) never reaches a bytecode boundary,
  so the deadline cannot fire until it returns. Guards must avoid unbounded
  regex on untrusted input.
- `os._exit()` ends the whole process: call `run_guard()` only from a
  single-purpose entry script, one guard per process.
- The deadline bounds `run_guard()` itself, not the entry script's imports
  before it.

Entry scripts under `hooks/` must wrap their own `sys.path` bootstrap and
`ccpr` import in a bare-stdlib `try`/`except` that exits 2, because
`run_guard()` cannot protect against a failed import of this package. See
`hooks/example_guard.py` for the pattern.
"""

import json
import sys
from dataclasses import dataclass

from ._watchdog import Watchdog, safe_print

# Cap on stdin size, applied before JSON parsing so an oversized payload
# fails closed instead of being buffered first.
DEFAULT_MAX_PAYLOAD_BYTES = 1_048_576  # 1 MiB

# Wall-clock budget for one run_guard() call. Far below Claude Code's 600 s
# default, which is fail-open on expiry.
DEFAULT_DEADLINE_SECONDS = 10

# The `timeout` (seconds) `ccpr init` registers for a guard hook. Above
# DEFAULT_DEADLINE_SECONDS so the harness's own deadline fires first; Claude
# Code's timeout is a distant backstop.
REGISTERED_HOOK_TIMEOUT_SECONDS = 30


@dataclass(frozen=True)
class Decision:
    """A guard's verdict on one hook event."""

    allowed: bool
    reason: str = ""

    def __post_init__(self):
        # Also enforced here, not only in block(): direct construction must not
        # bypass the invariant.
        if not self.allowed and not self.reason:
            raise ValueError("a block Decision requires a non-empty reason")

    @classmethod
    def allow(cls, reason=""):
        return cls(allowed=True, reason=reason)

    @classmethod
    def block(cls, reason):
        return cls(allowed=False, reason=reason)


class GuardFailedClosed(Exception):
    """Internal signal: stop and fail closed with this reason."""


def read_payload(stdin, max_payload_bytes=DEFAULT_MAX_PAYLOAD_BYTES):
    """Public wrapper around the bounded stdin read and JSON parse of
    `run_guard()`; raises `GuardFailedClosed`. Shared with
    `ccpr.hooks.context_harness`.
    """
    return _read_payload(stdin, max_payload_bytes)


def validate_payload_shape(payload, required_fields):
    """Public wrapper around the required-fields shape check; raises
    `GuardFailedClosed`.
    """
    _validate_shape(payload, required_fields)


def _read_payload(stdin, max_payload_bytes):
    # Read one character beyond the cap to tell an over-cap stream from one of
    # exactly the cap, without buffering more.
    raw = stdin.read(max_payload_bytes + 1)
    if len(raw) > max_payload_bytes:
        raise GuardFailedClosed(f"payload exceeds the {max_payload_bytes}-byte size cap")
    if not raw or not raw.strip():
        raise GuardFailedClosed("empty stdin (expected a JSON hook payload)")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise GuardFailedClosed(f"invalid JSON on stdin: {exc}") from exc
    if not isinstance(payload, dict):
        raise GuardFailedClosed(f"expected a JSON object, got {type(payload).__name__}")
    return payload


def _validate_shape(payload, required_fields):
    for field_name, expected_type in required_fields.items():
        if field_name not in payload:
            raise GuardFailedClosed(f"missing required field {field_name!r}")
        value = payload[field_name]
        # isinstance(True, int) is True; a bool must not satisfy an int field.
        type_ok = isinstance(value, expected_type) and not (
            expected_type is int and isinstance(value, bool)
        )
        if not type_ok:
            raise GuardFailedClosed(
                f"field {field_name!r}: expected {expected_type.__name__}, "
                f"got {type(value).__name__}"
            )


def run_guard(
    decide,
    *,
    name,
    required_fields=None,
    stdin=None,
    stdout=None,
    stderr=None,
    max_payload_bytes=DEFAULT_MAX_PAYLOAD_BYTES,
    deadline_seconds=DEFAULT_DEADLINE_SECONDS,
):
    """Run one guard end to end and return the process exit code.

    `decide` is called only after the stdin size cap and the `required_fields`
    (`{field_name: expected_type}`) check pass. Any failure becomes exit 2 with
    a `failed closed` message on stderr; an allowing reason is printed to
    stdout, a blocking reason to stderr.

    Never raises, including from its own `print()`: if the report cannot be
    delivered the outcome is forced to exit 2. If the wall-clock deadline
    expires, the process is terminated via `os._exit(2)` and this function
    never returns.
    """
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    required_fields = required_fields or {}

    watchdog = Watchdog(
        deadline_seconds=deadline_seconds,
        message_prefix=f"ccpr guard {name} failed closed",
        stream=stderr,
        exit_code=2,
    )

    try:
        payload = _read_payload(stdin, max_payload_bytes)
        _validate_shape(payload, required_fields)
        decision = decide(payload)
        if not isinstance(decision, Decision):
            raise GuardFailedClosed(
                f"guard returned {type(decision).__name__}, expected Decision"
            )

        if decision.allowed:

            def report():
                if decision.reason:
                    print(f"ccpr guard {name} allowed: {decision.reason}", file=stdout)

            result = watchdog.finish(0, report)
        else:

            def report():
                print(f"ccpr guard {name} blocked: {decision.reason}", file=stderr)

            result = watchdog.finish(2, report)
    except GuardFailedClosed as exc:

        def report(exc=exc):
            safe_print(f"ccpr guard {name} failed closed: {exc}", stderr)

        result = watchdog.finish(2, report)
    except BaseException as exc:  # deliberate catch-all: fail closed, never re-raise.
        # BaseException: SystemExit/KeyboardInterrupt must fail closed too, or
        # they would set the interpreter's own exit code.
        def report(exc=exc):
            safe_print(
                f"ccpr guard {name} failed closed: unhandled {type(exc).__name__}: {exc}",
                stderr,
            )

        result = watchdog.finish(2, report)

    if result is None:
        # The timer won the race and os._exit() is imminent. Kept so the function
        # still returns a fail-closed value if os._exit is ever a test double.
        return 2
    return result
