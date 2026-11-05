"""In-process tests for the wall-clock deadline of both hook harnesses
(`run_guard()` fails closed with exit 2, `run_context_hook()` degrades with
exit 0), with `os._exit` replaced by a recorder.

The subprocess tests (test_hook_deadline.py, test_hook_context_deadline.py)
prove the process really terminates; these pin the bookkeeping around it: who
wins when the deadline and the result race, what is printed where, which exit
code each harness uses. The race is made deterministic by having the handler
(or the report write) block until the recorded `os._exit` fires, so no test
depends on a sleep lasting "long enough".
"""

import io
import json
from dataclasses import dataclass

import pytest

from ccpr.hooks.context_harness import ContextResult, run_context_hook
from ccpr.hooks.harness import Decision, run_guard

DEADLINE = 0.05
NEVER_FIRES = 3600  # a deadline no normal run reaches, however loaded the machine
WAIT = 5  # upper bound for event waits; only ever reached when a test would fail anyway
PAYLOAD = json.dumps({"session_id": "abc"})


@pytest.fixture
def exits(exit_recorder):
    """Records every `os._exit(code)` instead of killing the test process."""
    return exit_recorder


class BlockingStream(io.StringIO):
    """A stream whose write blocks until `release` is set (a full pipe)."""

    def __init__(self, release):
        super().__init__()
        self._release = release

    def write(self, text):
        self._release.wait(WAIT)
        return super().write(text)


class BrokenStream(io.StringIO):
    def write(self, text):
        raise BrokenPipeError("closed")


@dataclass
class Harness:
    name: str
    timeout_exit_code: int
    run: object  # (handler, streams, **kw) -> exit code
    ok: object  # () -> what a handler returns for "all fine"
    notice_stream: str  # which of the streams gets the deadline notice
    ok_output_stream: str
    ok_output: str
    notice_prefix: str


def _run_guard(handler, streams, deadline_seconds=DEADLINE, **kwargs):
    return run_guard(
        handler,
        name="fx",
        stdin=io.StringIO(PAYLOAD),
        stdout=streams["stdout"],
        stderr=streams["stderr"],
        deadline_seconds=deadline_seconds,
        **kwargs,
    )


def _run_context(handler, streams, deadline_seconds=DEADLINE, **kwargs):
    return run_context_hook(
        handler,
        name="fx",
        stdin=io.StringIO(PAYLOAD),
        stdout=streams["stdout"],
        stderr=streams["stderr"],
        env={},
        deadline_seconds=deadline_seconds,
        degrade_to_stderr=True,
        **kwargs,
    )


GUARD = Harness("guard", 2, _run_guard, lambda: Decision.allow("fine"), "stderr", "stdout", "ccpr guard fx allowed: fine", "ccpr guard fx failed closed")
CONTEXT = Harness("context", 0, _run_context, lambda: ContextResult(text="fine"), "stderr", "stdout", "fine", "[ccpr] fx unavailable")


@pytest.fixture(params=[GUARD, CONTEXT], ids=lambda h: h.name)
def harness(request):
    return request.param


def _streams(**overrides):
    streams = {"stdout": io.StringIO(), "stderr": io.StringIO()}
    streams.update(overrides)
    return streams


def test_normal_completion_never_fires_the_deadline(harness, exits):
    streams = _streams()

    code = harness.run(lambda payload: harness.ok(), streams, deadline_seconds=NEVER_FIRES)

    assert exits == []
    assert len(exits.watchdogs) == 1
    assert exits.all_timers_disarmed()
    assert code == 0
    assert harness.ok_output in streams[harness.ok_output_stream].getvalue()
    assert "deadline" not in streams["stderr"].getvalue()


def test_a_handler_overrunning_the_deadline_ends_the_process_with_the_harness_exit_code(harness, exits):
    streams = _streams()

    def handler(payload):
        exits.fired.wait(WAIT)  # hangs until the deadline killed the process
        return harness.ok()

    code = harness.run(handler, streams)

    assert exits == [harness.timeout_exit_code]
    assert streams[harness.notice_stream].getvalue() == f"{harness.notice_prefix}: deadline of {DEADLINE}s exceeded\n"
    # Were os._exit real the function would never return; with a double it still
    # returns the verdict the deadline chose, not the late handler's.
    assert code == harness.timeout_exit_code


def test_deadline_firing_while_the_report_is_blocked_still_wins(harness, exits):
    # The handler is fast; the report write blocks (full pipe) until the
    # deadline has fired. The deadline verdict must stand, once.
    streams = _streams(stdout=BlockingStream(exits.fired))

    code = harness.run(lambda payload: harness.ok(), streams)

    assert exits == [harness.timeout_exit_code]
    assert streams["stderr"].getvalue().count("deadline of") == 1
    assert code == harness.timeout_exit_code


def test_an_unwritable_notice_stream_does_not_stop_the_deadline_exit(harness, exits):
    streams = _streams(stderr=BrokenStream())

    harness.run(lambda payload: exits.fired.wait(WAIT) and harness.ok(), streams)

    assert exits == [harness.timeout_exit_code]


def test_a_raising_handler_is_reported_once_and_does_not_fire_the_deadline(harness, exits):
    streams = _streams()

    def handler(payload):
        raise RuntimeError("boom")

    code = harness.run(handler, streams, deadline_seconds=NEVER_FIRES)

    assert exits == []
    assert len(exits.watchdogs) == 1
    assert exits.all_timers_disarmed()
    assert code == harness.timeout_exit_code  # guard: 2 (fail closed); context: 0 (degrade)
    assert streams["stderr"].getvalue().count("boom") == 1


def test_a_report_that_cannot_be_delivered_gets_the_harness_failure_exit_code(harness, exits):
    streams = _streams(stdout=BrokenStream())

    code = harness.run(lambda payload: harness.ok(), streams, deadline_seconds=NEVER_FIRES)

    assert exits == []
    assert len(exits.watchdogs) == 1
    assert exits.all_timers_disarmed()
    assert code == harness.timeout_exit_code
    assert streams["stderr"].getvalue() == f"{harness.notice_prefix}: report delivery failed\n"


def test_context_notice_goes_to_stdout_unless_degrading_to_stderr(exits):
    streams = _streams()

    code = run_context_hook(
        lambda payload: exits.fired.wait(WAIT) and "late",
        name="fx",
        stdin=io.StringIO(PAYLOAD),
        stdout=streams["stdout"],
        stderr=streams["stderr"],
        env={},
        deadline_seconds=DEADLINE,
    )

    assert code == 0
    # (the late handler's text may follow: with a real os._exit the process is gone by then)
    assert streams["stdout"].getvalue().startswith(f"[ccpr] fx unavailable: deadline of {DEADLINE}s exceeded\n")
    assert streams["stderr"].getvalue() == ""


class WriteCountingStream(io.StringIO):
    """Counts every `write` call as it starts, then blocks until `release` is set."""

    def __init__(self, release):
        super().__init__()
        self._release = release
        self.write_calls = []

    def write(self, text):
        self.write_calls.append(text)
        self._release.wait(WAIT)
        return super().write(text)


def _run_json_context(handler, stdout, stdin_text=PAYLOAD, deadline_seconds=DEADLINE):
    return run_context_hook(
        handler,
        name="fx",
        stdin=io.StringIO(stdin_text),
        stdout=stdout,
        stderr=io.StringIO(),
        env={},
        deadline_seconds=deadline_seconds,
        json_event="SessionStart",
    )


def test_json_report_still_writing_at_the_deadline_gets_no_second_write_from_the_watchdog(exits):
    stdout = WriteCountingStream(exits.fired)

    _run_json_context(lambda payload: ContextResult(text="fine"), stdout)

    assert exits == [0]
    assert len(stdout.write_calls) == 1
    assert json.loads(stdout.write_calls[0])["hookSpecificOutput"]["additionalContext"] == "fine"


def test_json_failure_line_still_writing_at_the_deadline_gets_no_second_write_from_the_watchdog(exits):
    stdout = WriteCountingStream(exits.fired)

    _run_json_context(lambda payload: ContextResult(text="unused"), stdout, stdin_text="not json")

    assert exits == [0]
    assert len(stdout.write_calls) == 1
    assert "[ccpr] fx unavailable" in json.loads(stdout.write_calls[0])["systemMessage"]


def test_json_report_that_raises_before_writing_falls_back_to_one_json_object_naming_the_failure(exits):
    stdout = io.StringIO()

    code = _run_json_context(lambda payload: ContextResult(text="fine", user_lines=(object(),)), stdout, deadline_seconds=NEVER_FIRES)

    obj = json.loads(stdout.getvalue())
    assert code == 0
    assert exits == []
    assert len(exits.watchdogs) == 1
    assert exits.all_timers_disarmed()
    assert "report delivery failed" in obj["systemMessage"]
    assert "report delivery failed" in obj["hookSpecificOutput"]["additionalContext"]
