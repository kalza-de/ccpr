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

    def __init__(self, *, deadline_seconds, message_prefix, stream, exit_code):
        self._deadline_seconds = deadline_seconds
        self._message_prefix = message_prefix
        self._stream = stream
        self._exit_code = exit_code
        self._lock = threading.Lock()
        self._reported = False
        self._timer = threading.Timer(deadline_seconds, self._fire)
        self._timer.daemon = True
        self._timer.start()

    def _fire(self):
        with self._lock:
            if self._reported:
                return
            self._reported = True

        def emit_message():
            safe_print(f"{self._message_prefix}: deadline of {self._deadline_seconds}s exceeded", self._stream)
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
            safe_print(f"{self._message_prefix}: report delivery failed", self._stream)
            exit_code = self._exit_code

        with self._lock:
            if self._reported:
                return None
            self._reported = True
            self._timer.cancel()
            return exit_code
