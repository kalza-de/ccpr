"""In-process tests for the wall-clock deadline of both hook harnesses
(`run_guard()` fails closed with exit 2, `run_context_hook()` degrades with
exit 0), with `os._exit` replaced by a recorder.

The subprocess tests (test_hook_deadline.py, test_hook_context_deadline.py)
prove the process really terminates; these pin the bookkeeping around it: who
wins when the deadline and the result race, what is printed where, which exit
code each harness uses. The deadline timer is never allowed to run out
(DEADLINE is an hour); each test fires the deadline itself, from the handler
or from inside the report write, so the order of deadline and result is fixed
by the test and no assertion depends on how long anything takes.
"""

import io
import json
from dataclasses import dataclass

import pytest

from ccpr.hooks.context_harness import ContextResult, run_context_hook
from ccpr.hooks.harness import Decision, run_guard

DEADLINE = 3600  # never runs out; tests trigger the deadline with `fire_deadline()`
PAYLOAD = json.dumps({"session_id": "abc"})


@pytest.fixture
def exits(exit_recorder):
    """Records every `os._exit(code)` instead of killing the test process."""
    return exit_recorder


def fire_deadline(exits):
    """Runs the deadline of the (only) watchdog of the test now, in this thread."""
    (watchdog,) = exits.watchdogs
    watchdog._fire()


class FiringStream(io.StringIO):
    """Records every `write` call, and runs `before_write` first (the deadline
    fires while the report is mid-write, as on a full pipe)."""

    def __init__(self, before_write=lambda: None):
        super().__init__()
        self._before_write = before_write
        self.write_calls = []

    def write(self, text):
        self.write_calls.append(text)
        self._before_write()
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


def _run_guard(handler, streams, **kwargs):
    return run_guard(
        handler,
        name="fx",
        stdin=io.StringIO(PAYLOAD),
        stdout=streams["stdout"],
        stderr=streams["stderr"],
        deadline_seconds=DEADLINE,
        **kwargs,
    )


def _run_context(handler, streams, **kwargs):
    return run_context_hook(
        handler,
        name="fx",
        stdin=io.StringIO(PAYLOAD),
        stdout=streams["stdout"],
        stderr=streams["stderr"],
        env={},
        deadline_seconds=DEADLINE,
        degrade_to_stderr=True,
        **kwargs,
    )


GUARD = Harness(
    "guard",
    2,
    _run_guard,
    lambda: Decision.allow("fine"),
    "stderr",
    "stdout",
    "ccpr guard fx allowed: fine",
    "ccpr guard fx failed closed",
)
CONTEXT = Harness(
    "context", 0, _run_context, lambda: ContextResult(text="fine"), "stderr", "stdout", "fine", "[ccpr] fx unavailable"
)


@pytest.fixture(params=[GUARD, CONTEXT], ids=lambda h: h.name)
def harness(request):
    return request.param


def _streams(**overrides):
    streams = {"stdout": io.StringIO(), "stderr": io.StringIO()}
    streams.update(overrides)
    return streams


def test_normal_completion_never_fires_the_deadline(harness, exits):
    streams = _streams()

    code = harness.run(lambda payload: harness.ok(), streams)

    assert exits == []
    assert len(exits.watchdogs) == 1
    assert exits.all_timers_disarmed()
    assert code == 0
    assert harness.ok_output in streams[harness.ok_output_stream].getvalue()
    assert "deadline" not in streams["stderr"].getvalue()


def test_a_handler_overrunning_the_deadline_ends_the_process_with_the_harness_exit_code(harness, exits):
    streams = _streams()

    def handler(payload):
        fire_deadline(exits)
        return harness.ok()

    code = harness.run(handler, streams)

    assert exits == [harness.timeout_exit_code]
    assert streams[harness.notice_stream].getvalue() == f"{harness.notice_prefix}: deadline of {DEADLINE}s exceeded\n"
    # Were os._exit real the function would never return; with a double it still
    # returns the verdict the deadline chose, not the late handler's.
    assert code == harness.timeout_exit_code


def test_deadline_firing_while_the_report_is_blocked_still_wins(harness, exits):
    # The handler is fast; the deadline fires while the report is being
    # written (full pipe). The deadline verdict must stand, once.
    streams = _streams(stdout=FiringStream(lambda: fire_deadline(exits)))

    code = harness.run(lambda payload: harness.ok(), streams)

    assert exits == [harness.timeout_exit_code]
    assert streams["stderr"].getvalue().count("deadline of") == 1
    assert code == harness.timeout_exit_code


def test_an_unwritable_notice_stream_does_not_stop_the_deadline_exit(harness, exits):
    streams = _streams(stderr=BrokenStream())

    def handler(payload):
        fire_deadline(exits)
        return harness.ok()

    harness.run(handler, streams)

    assert exits == [harness.timeout_exit_code]


def test_a_raising_handler_is_reported_once_and_does_not_fire_the_deadline(harness, exits):
    streams = _streams()

    def handler(payload):
        raise RuntimeError("boom")

    code = harness.run(handler, streams)

    assert exits == []
    assert len(exits.watchdogs) == 1
    assert exits.all_timers_disarmed()
    assert code == harness.timeout_exit_code  # guard: 2 (fail closed); context: 0 (degrade)
    assert streams["stderr"].getvalue().count("boom") == 1


def test_a_report_that_cannot_be_delivered_gets_the_harness_failure_exit_code(harness, exits):
    streams = _streams(stdout=BrokenStream())

    code = harness.run(lambda payload: harness.ok(), streams)

    assert exits == []
    assert len(exits.watchdogs) == 1
    assert exits.all_timers_disarmed()
    assert code == harness.timeout_exit_code
    assert streams["stderr"].getvalue() == f"{harness.notice_prefix}: report delivery failed\n"


def test_context_notice_goes_to_stdout_unless_degrading_to_stderr(exits):
    streams = _streams()

    def handler(payload):
        fire_deadline(exits)
        return "late"

    code = run_context_hook(
        handler,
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


def _run_json_context(handler, stdout, stdin_text=PAYLOAD):
    return run_context_hook(
        handler,
        name="fx",
        stdin=io.StringIO(stdin_text),
        stdout=stdout,
        stderr=io.StringIO(),
        env={},
        deadline_seconds=DEADLINE,
        json_event="SessionStart",
    )


def test_json_report_still_writing_at_the_deadline_gets_no_second_write_from_the_watchdog(exits):
    stdout = FiringStream(lambda: fire_deadline(exits))

    _run_json_context(lambda payload: ContextResult(text="fine"), stdout)

    assert exits == [0]
    assert len(stdout.write_calls) == 1
    assert json.loads(stdout.write_calls[0])["hookSpecificOutput"]["additionalContext"] == "fine"


def test_json_failure_line_still_writing_at_the_deadline_gets_no_second_write_from_the_watchdog(exits):
    stdout = FiringStream(lambda: fire_deadline(exits))

    _run_json_context(lambda payload: ContextResult(text="unused"), stdout, stdin_text="not json")

    assert exits == [0]
    assert len(stdout.write_calls) == 1
    message = json.loads(stdout.write_calls[0])["systemMessage"]
    assert "[ccpr] fx unavailable" in message
    assert "deadline" not in message


def test_json_report_that_raises_before_writing_falls_back_to_one_json_object_naming_the_failure(exits):
    stdout = io.StringIO()

    code = _run_json_context(lambda payload: ContextResult(text="fine", user_lines=(object(),)), stdout)

    obj = json.loads(stdout.getvalue())
    assert code == 0
    assert exits == []
    assert len(exits.watchdogs) == 1
    assert exits.all_timers_disarmed()
    assert "report delivery failed" in obj["systemMessage"]
    assert "report delivery failed" in obj["hookSpecificOutput"]["additionalContext"]
