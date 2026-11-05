"""Execution harness for Claude Code context hooks (`SessionStart`,
`UserPromptSubmit`, `SubagentStart`).

Not guards, and the opposite of `ccpr.hooks.harness.run_guard()`: a context
hook must never block what it is attached to. Exit 2 blocks a
`UserPromptSubmit` outright and shows a noisy error on `SessionStart` (verified
against https://code.claude.com/docs/en/hooks). So `run_context_hook()` always
returns 0; any failure (bad stdin, exception in `build()`, deadline overrun,
wrong return type) degrades to one `[ccpr] <name> unavailable: <reason>` line
as the hook's context text. Plain stdout on exit 0 is added to the model's
context but not shown to the user, so `UserPromptSubmit` uses it as is.
`SessionStart` runs with `json_event`: stdout is exactly one JSON object
(`hookSpecificOutput.additionalContext` = the text, plus a `systemMessage`,
which the user sees, only when `ContextResult.user_lines` is not empty), and
its failure and deadline lines come in the same shape. A deadline that
expires while that object is still being written ends the process by
`os._exit` and can leave it truncated. `SubagentStart` needs
a JSON envelope too, so its failure line goes to stderr
(`degrade_to_stderr`) and stdout stays valid JSON or empty. See
docs/adr/0005-team-mcp-guards-and-context-hooks.md.

Reuses `harness.read_payload()` and `validate_payload_shape()` (a hung or
oversized stdin is as real a risk here) and the deadline of
`ccpr.hooks._watchdog`, here with exit code 0.

A failure to start `ccpr` at all is handled by the generated hook command
(`ccpr hook <name> 2>/dev/null || {...}`, see `ccpr.install.settings`), which
exits 1, a non-blocking error, with a one-line message on stderr.
"""

import json
import os
import re
import shlex
import sys
from dataclasses import dataclass, field

from ._watchdog import Watchdog, safe_print
from .harness import (
    DEFAULT_DEADLINE_SECONDS,
    DEFAULT_MAX_PAYLOAD_BYTES,
    GuardFailedClosed,
    read_payload,
    validate_payload_shape,
)


@dataclass(frozen=True)
class ContextResult:
    """What a context hook's `build(payload)` returns.

    `text` is injected via stdout (empty means nothing to add). `env_updates`
    is appended to `$CLAUDE_ENV_FILE` as `export NAME=value` lines. A plain
    `str` from `build()` is shorthand for `ContextResult(text=...)`. `user_lines`
    are the lines a JSON-mode hook (`json_event`) also shows the user.
    """

    text: str = ""
    user_lines: tuple = ()
    env_updates: dict = field(default_factory=dict)


# `\A`/`\Z` rather than `^`/`$`: `$` also matches before a trailing newline,
# and "CCPR_SESSION_ID\n" is not a valid shell identifier.
_SAFE_ENV_VAR_NAME_RE = re.compile(r"\A[A-Za-z_][A-Za-z0-9_]*\Z")


def _apply_env_updates(env, updates):
    """Append `updates` to `$CLAUDE_ENV_FILE` as `export NAME=value` lines; a
    no-op if the variable is unset (a Claude Code version without it).

    Names must match a shell-identifier allowlist (defense in depth against a
    future caller building them from variable input; values go through
    `shlex.quote()`). The file is opened with `O_NOFOLLOW`, a cheap precaution
    for a blind append-only write.

    Raises on any failure; `run_context_hook()` treats that as best-effort so a
    failed export never costs the hook its context text.
    """
    env_file = (env or {}).get("CLAUDE_ENV_FILE")
    if not env_file or not updates:
        return

    for name in updates:
        if not _SAFE_ENV_VAR_NAME_RE.match(name):
            raise ValueError(f"refusing to export an unsafe environment variable name: {name!r}")

    lines = "".join(f"export {name}={shlex.quote(value)}\n" for name, value in updates.items())

    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(env_file, flags, 0o600)
    try:
        os.write(fd, lines.encode("utf-8"))
    finally:
        os.close(fd)


def _event_json(event, additional_context, system_message=""):
    body = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": additional_context}}
    if system_message:
        body["systemMessage"] = system_message
    return json.dumps(body) + "\n"


def run_context_hook(
    build,
    *,
    name,
    required_fields=None,
    stdin=None,
    stdout=None,
    stderr=None,
    env=None,
    max_payload_bytes=DEFAULT_MAX_PAYLOAD_BYTES,
    deadline_seconds=DEFAULT_DEADLINE_SECONDS,
    degrade_to_stderr=False,
    json_event=None,
):
    """Run one context hook end to end. Always returns `0`.

    `build(payload)` returns a `ContextResult` or a `str`. Any failure is turned
    into one `[ccpr] <name> unavailable: <reason>` line on stdout, never a
    non-zero exit or a raised exception. With `degrade_to_stderr` that line goes to
    stderr instead, for a hook whose stdout must stay valid JSON or empty.

    With `json_event` (e.g. `"SessionStart"`) stdout is exactly one JSON object,
    written in one call: `hookSpecificOutput.additionalContext` is the text, and
    `systemMessage` (shown to the user) the `user_lines`, present only if there
    are any. The failure and deadline lines are delivered in the same shape, as
    both `systemMessage` and `additionalContext`.

    A wall-clock deadline covers stdin, `build()` and reporting, like
    `run_guard()`, but ends in `os._exit(0)`. With `json_event`, a deadline that
    fires after the report began writing adds nothing, but the exit can cut a
    write that is blocked (a full pipe): stdout is then a truncated JSON object.
    """
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    env = os.environ if env is None else env
    required_fields = required_fields or {}
    notice_stream = stderr if degrade_to_stderr else stdout

    watchdog = Watchdog(
        deadline_seconds=deadline_seconds,
        message_prefix=f"[ccpr] {name} unavailable",
        stream=notice_stream,
        exit_code=0,
        render=(lambda line: _event_json(json_event, line, line)) if json_event else None,
    )

    def deliver(line):
        if json_event is None:
            safe_print(line, notice_stream)
            return
        document = _event_json(json_event, line, line)
        if watchdog.begin_write():
            notice_stream.write(document)

    try:
        payload = read_payload(stdin, max_payload_bytes)
        validate_payload_shape(payload, required_fields)
        result = build(payload)
        if isinstance(result, str):
            result = ContextResult(text=result)
        if not isinstance(result, ContextResult):
            raise GuardFailedClosed(f"build() returned {type(result).__name__}, expected ContextResult or str")

        def report():
            if result.env_updates:
                try:
                    _apply_env_updates(env, result.env_updates)
                except Exception:
                    # Best-effort: a failed export must not cost the context text.
                    pass
            if json_event:
                document = _event_json(json_event, result.text, "\n".join(result.user_lines))
                if watchdog.begin_write():
                    stdout.write(document)
            elif result.text:
                print(result.text, file=stdout)

        exit_code = watchdog.finish(0, report)
    except GuardFailedClosed as exc:

        def report(exc=exc):
            deliver(f"[ccpr] {name} unavailable: {exc}")

        exit_code = watchdog.finish(0, report)
    except BaseException as exc:  # deliberate catch-all: degrade gracefully, never raise or block.

        def report(exc=exc):
            deliver(f"[ccpr] {name} unavailable: unhandled {type(exc).__name__}: {exc}")

        exit_code = watchdog.finish(0, report)

    if exit_code is None:
        # The timer won the race and is tearing the process down (same window as
        # in run_guard()).
        return 0
    return exit_code
