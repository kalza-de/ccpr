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
