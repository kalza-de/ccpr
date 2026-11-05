"""`Watchdog.begin_write()`: once a report has started writing, the deadline
writes nothing more to the stream (it still exits)."""

import io
import threading

from ccpr.hooks import _watchdog
from ccpr.hooks._watchdog import Watchdog


def _fire_after_deadline(monkeypatch, *, begin_write):
    exits = []
    exited = threading.Event()

    def record_exit(code):
        exits.append(code)
        exited.set()

    monkeypatch.setattr(_watchdog.os, "_exit", record_exit)
    stream = io.StringIO()
    watchdog = Watchdog(deadline_seconds=0.05, message_prefix="[ccpr] x unavailable", stream=stream, exit_code=0)
    if begin_write:
        watchdog.begin_write()
    assert exited.wait(5)
    return stream.getvalue(), exits


def test_deadline_after_begin_write_writes_nothing_but_still_exits(monkeypatch):
    written, exits = _fire_after_deadline(monkeypatch, begin_write=True)

    assert written == ""
    assert exits == [0]


def test_deadline_without_begin_write_still_writes_its_line(monkeypatch):
    written, exits = _fire_after_deadline(monkeypatch, begin_write=False)

    assert "deadline of 0.05s exceeded" in written
    assert exits == [0]


def test_begin_write_before_the_deadline_returns_true(monkeypatch):
    monkeypatch.setattr(_watchdog.os, "_exit", lambda code: None)
    watchdog = Watchdog(deadline_seconds=60, message_prefix="[ccpr] x unavailable", stream=io.StringIO(), exit_code=0)

    assert watchdog.begin_write() is True


def test_deadline_line_and_report_are_never_both_written(monkeypatch):
    monkeypatch.setattr(_watchdog.os, "_exit", lambda code: None)
    in_render = threading.Event()
    release_render = threading.Event()

    def blocking_render(line):
        in_render.set()
        release_render.wait(5)
        return line + "\n"

    line_written = threading.Event()

    class SignallingStream(io.StringIO):
        def write(self, text):
            result = super().write(text)
            line_written.set()
            return result

    stream = SignallingStream()
    watchdog = Watchdog(
        deadline_seconds=0.05,
        message_prefix="[ccpr] x unavailable",
        stream=stream,
        exit_code=0,
        render=blocking_render,
    )
    assert in_render.wait(5)

    granted = []

    def report():
        if watchdog.begin_write():
            granted.append(True)
            stream.write("REPORT\n")

    reporter = threading.Thread(target=report, daemon=True)
    reporter.start()
    reporter.join(timeout=0.2)
    release_render.set()
    reporter.join(timeout=5)
    assert line_written.wait(5)

    assert granted == []
    assert stream.getvalue() == "[ccpr] x unavailable: deadline of 0.05s exceeded\n"


def test_forced_exit_comes_although_a_failed_report_notice_blocks_on_the_stream(monkeypatch):
    exited = threading.Event()
    monkeypatch.setattr(_watchdog.os, "_exit", lambda code: exited.set())
    stream_blocked = threading.Event()
    release_stream = threading.Event()

    class BlockingStream(io.StringIO):
        def write(self, text):
            stream_blocked.set()
            release_stream.wait(10)
            return super().write(text)

    watchdog = Watchdog(
        deadline_seconds=0.3, message_prefix="[ccpr] x unavailable", stream=BlockingStream(), exit_code=0
    )

    def failing_report():
        raise RuntimeError("boom")

    finisher = threading.Thread(target=lambda: watchdog.finish(0, failing_report), daemon=True)
    finisher.start()
    assert stream_blocked.wait(5)

    try:
        assert exited.wait(5)
    finally:
        release_stream.set()
        finisher.join(timeout=5)
