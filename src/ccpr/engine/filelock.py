"""A cross-platform, blocking, timeout-bounded exclusive file lock.

Serializes read-modify-write cycles in the flat-file work-item store
(`ccpr.engine.workitems.files`).

POSIX: `fcntl.flock(LOCK_EX | LOCK_NB)`. Windows: `msvcrt.locking()` over the
sentinel file's first byte. Both release when the handle closes, including on
an exception inside the `with` block.

Blocking is polling of the non-blocking primitive: the native blocking calls
accept no timeout, and a stuck holder must not wedge every other writer, so
`LockTimeoutError` is raised instead.
"""

from ..errors import EngineError
import contextlib
import os
import stat
import sys
import time
from pathlib import Path

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

DEFAULT_TIMEOUT = 10.0  # seconds
_POLL_INTERVAL = 0.05  # seconds


class UnsafeLockFileError(EngineError, OSError):
    """The lock file is a symlink, directory, FIFO or otherwise cannot be opened safely."""


class LockTimeoutError(EngineError):
    """Raised when the lock could not be acquired within its timeout."""


@contextlib.contextmanager
def exclusive_lock(path, *, timeout=None):
    """Hold an exclusive lock on the sentinel file at `path` for the `with` block,
    creating the file (and parent directories) if needed.

    Polls until the lock is acquired or `timeout` seconds (`DEFAULT_TIMEOUT`,
    looked up at call time so tests can monkeypatch it) elapse, then raises
    `LockTimeoutError`.

    `path` is opened through one `O_NOFOLLOW | O_CREAT` descriptor (no
    `O_TRUNC`) and must be a regular file: a plain `open(path, "a+b")` would
    follow a symlink and create or lock a file outside the project. A symlink
    or directory raises `UnsafeLockFileError`, an `OSError` as well as an
    `EngineError`, so callers that catch `OSError` keep working.
    """
    if timeout is None:
        timeout = DEFAULT_TIMEOUT

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    # O_RDWR, not O_RDONLY/O_WRONLY: opening a FIFO read- or write-only blocks
    # until a peer appears, read-write never does. The S_ISREG check below
    # rejects the FIFO, but only after open() has returned -- keep O_RDWR.
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o666)
    except OSError as exc:
        raise UnsafeLockFileError(f"{path}: {exc.strerror or exc}") from exc
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise UnsafeLockFileError(f"{path}: not a regular file")
        handle = os.fdopen(fd, "r+b")
    except BaseException:
        os.close(fd)
        raise

    try:
        # msvcrt.locking() locks a byte range, so a zero-byte file has nothing
        # to lock; ensure one byte exists (irrelevant to fcntl.flock()).
        if os.fstat(handle.fileno()).st_size == 0:
            handle.write(b"0")
            handle.flush()

        deadline = time.monotonic() + timeout
        while True:
            try:
                _try_lock(handle)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise LockTimeoutError(
                        f"could not acquire the lock at {path} within {timeout}s -- "
                        "another ccpr process is likely mid-write"
                    )
                time.sleep(_POLL_INTERVAL)
        try:
            yield
        finally:
            _unlock(handle)
    finally:
        handle.close()


def _try_lock(handle):
    if sys.platform == "win32":
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(handle):
    if sys.platform == "win32":
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
