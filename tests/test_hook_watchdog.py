"""`Watchdog.begin_write()`: once a report has started writing, the deadline
writes nothing more to the stream (it still exits)."""

import io
import threading

from ccpr.hooks import _watchdog as watchdog_module
from ccpr.hooks._watchdog import Watchdog

NEVER_FIRES = 60  # the deadline timer is never allowed to run out; tests trigger the deadline with `_fire()`
WAIT = 10  # hang guard for event waits; only reached when a test would fail anyway


class SignallingStream(io.StringIO):
    def __init__(self):
        super().__init__()
        self.wrote = threading.Event()

    def write(self, text):
        result = super().write(text)
        self.wrote.set()
        return result


def _watchdog(stream, **kwargs):
    return Watchdog(
        deadline_seconds=NEVER_FIRES, message_prefix="[ccpr] x unavailable", stream=stream, exit_code=0, **kwargs
    )


def _fire_deadline(exit_recorder, *, begin_write):
    stream = SignallingStream()
    watchdog = _watchdog(stream)
    if begin_write:
        watchdog.begin_write()
    watchdog._fire()
    assert exit_recorder.fired.is_set()
    if not begin_write:
        assert stream.wrote.wait(WAIT)
    return stream.getvalue(), list(exit_recorder)


def test_deadline_after_begin_write_writes_nothing_but_still_exits(exit_recorder):
    written, exits = _fire_deadline(exit_recorder, begin_write=True)

    assert written == ""
    assert exits == [0]


def test_deadline_without_begin_write_still_writes_its_line(exit_recorder):
    written, exits = _fire_deadline(exit_recorder, begin_write=False)

    assert "deadline of 60s exceeded" in written
    assert exits == [0]


def test_begin_write_before_the_deadline_returns_true(exit_recorder):
    watchdog = _watchdog(io.StringIO())

    assert watchdog.begin_write() is True
    watchdog.finish(0, lambda: None)

    assert exit_recorder.all_timers_disarmed()
    assert exit_recorder == []


class _ContentionSignallingLock:
    """A lock that sets `settled` as soon as a thread finds it held, before blocking."""

    def __init__(self, settled):
        self._lock = threading.Lock()
        self._settled = settled

    def __enter__(self):
        if self._lock.locked():
            self._settled.set()
        self._lock.acquire()

    def __exit__(self, *exc_info):
        self._lock.release()


def test_deadline_line_and_report_are_never_both_written(exit_recorder):
    in_render = threading.Event()
    release_render = threading.Event()
    settled = threading.Event()

    def blocking_render(line):
        in_render.set()
        release_render.wait(WAIT)
        return line + "\n"

    stream = SignallingStream()
    watchdog = _watchdog(stream, render=blocking_render)
    watchdog._write_lock = _ContentionSignallingLock(settled)
    firing = exit_recorder.start_thread(watchdog._fire)
    assert in_render.wait(WAIT)

    granted = []

    def report():
        try:
            if watchdog.begin_write():
                granted.append(True)
                stream.write("REPORT\n")
        finally:
            settled.set()

    reporter = threading.Thread(target=report, daemon=True)
    reporter.start()
    # Either the report found the stream claimed and is now blocked behind the
    # deadline line, or it was granted the write: both are settled here.
    assert settled.wait(WAIT)
    release_render.set()
    reporter.join(WAIT)
    firing.join(WAIT)
    assert stream.wrote.wait(WAIT)

    assert granted == []
    assert stream.getvalue() == "[ccpr] x unavailable: deadline of 60s exceeded\n"
    assert exit_recorder == [0]


def test_forced_exit_comes_although_a_failed_report_notice_blocks_on_the_stream(exit_recorder, monkeypatch):
    monkeypatch.setattr(
        watchdog_module, "DEADLINE_MESSAGE_GRACE_SECONDS", 0.01
    )  # the blocked write is abandoned after this
    stream_blocked = threading.Event()
    release_stream = threading.Event()

    class BlockingStream(io.StringIO):
        def write(self, text):
            stream_blocked.set()
            release_stream.wait(WAIT)
            return super().write(text)

    watchdog = _watchdog(BlockingStream())

    def failing_report():
        raise RuntimeError("boom")

    finisher = exit_recorder.start_thread(lambda: watchdog.finish(0, failing_report))
    assert stream_blocked.wait(WAIT)
    exit_recorder.start_thread(watchdog._fire)

    try:
        assert exit_recorder.fired.wait(WAIT)
    finally:
        release_stream.set()
        finisher.join(WAIT)
