"""The wall-clock deadline shared by the guard harness and the context harness.

Both harnesses bound stdin reading, the handler and reporting with the same
mechanism and differ only in what an expired deadline means: a guard fails
closed (exit 2), a context hook degrades (exit 0). Each passes its own exit
code and message prefix.

A daemon `threading.Timer` (not `SIGALRM`, which is POSIX-only and cannot
interrupt a blocked read on Windows). When it fires it writes one message from
a separate daemon thread with a short grace period, then `os._exit(code)`
unconditionally: the stream may be the very pipe a stuck report is blocked on.

Race between timer and result: `finish()` runs `report()` before touching the
lock and only then test-and-sets `reported` and cancels the timer, so a
`report()` that blocks on a full pipe cannot disarm the watchdog. Whichever
side sets `reported` first wins; the other becomes a no-op. The lock+flag pair
is the correctness guarantee, `timer.cancel()` only an optimisation.

A report that must leave the stream valid as a whole (one JSON object) calls
`begin_write()` right before its single write and writes only if it returned
True; from then on the watchdog writes nothing more (it still exits), and if the
watchdog wrote first the report stays silent, so the stream never holds a report
plus a deadline line. `render` turns the watchdog's own lines into what it writes
(default: the line itself, newline-terminated by `print`).
"""

import os
import threading

# Grace period for the deadline's diagnostic message write; termination is
# never gated on it.
DEADLINE_MESSAGE_GRACE_SECONDS = 0.5


def safe_print(message, stream):
    """`print(message, file=stream)`, swallowing anything `write()` raises
    (closed pipe, `UnicodeEncodeError` from a lone surrogate). Used only on
    paths already committed to their final exit code.
    """
    try:
        print(message, file=stream)
    except BaseException:
        pass


class Watchdog:
    """Arms the deadline on construction.

    `message_prefix` starts every line the watchdog writes (`<prefix>: deadline
    of Ns exceeded`, `<prefix>: report delivery failed`). `exit_code` is both
    the process exit code on timeout and the forced result when a report
    cannot be delivered.
    """

    def __init__(self, *, deadline_seconds, message_prefix, stream, exit_code, render=None):
        self._deadline_seconds = deadline_seconds
        self._message_prefix = message_prefix
        self._stream = stream
        self._exit_code = exit_code
        self._render = render
        self._writing = False
        self._said = False
        self._lock = threading.Lock()
        # Separate from `_lock`: `_fire` takes `_lock` before the forced exit and
        # must never wait on a stream write, which `_write_lock` is held across.
        self._write_lock = threading.Lock()
        self._reported = False
        self._timer = threading.Timer(deadline_seconds, self._fire)
        self._timer.daemon = True
        self._timer.start()

    def begin_write(self):
        """Claim the stream for the report's single write.

        Returns True if the report may write (the watchdog then writes nothing
        more); False if the watchdog has already written its own line, in which
        case the report must not write.
        """
        with self._write_lock:
            if self._said:
                return False
            self._writing = True
            return True

    def _say(self, line):
        with self._write_lock:
            if self._writing:
                return
            self._write(line)
            self._said = True

    def _write(self, line):
        if self._render is None:
            safe_print(line, self._stream)
            return
        try:
            self._stream.write(self._render(line))
        except BaseException:
            pass

    def _fire(self):
        with self._lock:
            if self._reported:
                return
            self._reported = True

        def emit_message():
            self._say(f"{self._message_prefix}: deadline of {self._deadline_seconds}s exceeded")
            try:
                self._stream.flush()
            except Exception:
                pass

        # The write runs in its own daemon thread with a bounded grace period:
        # the stream may be the pipe a stuck report() is already blocked on. The
        # catch-all ensures os._exit() below always runs, even if the thread
        # cannot be started.
        try:
            writer = threading.Thread(target=emit_message, daemon=True)
            writer.start()
            writer.join(timeout=DEADLINE_MESSAGE_GRACE_SECONDS)
        except BaseException:
            pass
        os._exit(self._exit_code)

    def finish(self, exit_code, report):
        """Deliver `report()`, disarm the deadline, return the exit code to use.

        A raising `report()` gets a best-effort fallback line and the forced
        `exit_code` of the watchdog (an unconfirmed positive marker must not
        count). Returns `None` if the deadline won the race and `os._exit()` is
        imminent.
        """
        try:
            report()
        except BaseException:
            self._say(f"{self._message_prefix}: report delivery failed")
            exit_code = self._exit_code

        with self._lock:
            if self._reported:
                return None
            self._reported = True
            self._timer.cancel()
            return exit_code
