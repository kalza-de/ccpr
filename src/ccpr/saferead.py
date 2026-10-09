"""The one safe file read: no symlink, no FIFO hang, regular files only, optional
size cap.

The file is opened once with `O_NOFOLLOW | O_NONBLOCK` and every check runs on
that descriptor (`fstat`), so there is no window between "is it a regular file?"
and the read for a symlink or FIFO to be swapped in. `O_NONBLOCK` keeps a FIFO
from hanging the open itself. Callers translate `UnsafeFileReadError` into
their own error type. Command modules may not call `os.open()` themselves
(static guard in `tests/test_cli_engine_no_backdoor.py`), so the syscalls live here.
"""

import errno
import os
import stat
from contextlib import contextmanager


class UnsafeFileReadError(Exception):
    """A path could not be read safely.

    `missing` is True when the file does not exist; `size` is the file's size
    when it was refused for exceeding the cap.
    """

    def __init__(self, message, *, missing=False, size=None):
        super().__init__(message)
        self.missing = missing
        self.size = size


@contextmanager
def _open_regular_file(path):
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise UnsafeFileReadError(f"refusing to follow a symlink: {path}") from exc
        raise UnsafeFileReadError(str(exc), missing=isinstance(exc, FileNotFoundError)) from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise UnsafeFileReadError(f"not a regular file: {path}")
        yield fd, st
    except OSError as exc:
        raise UnsafeFileReadError(str(exc)) from exc
    finally:
        os.close(fd)


def ensure_regular_file(path):
    """Raise `UnsafeFileReadError` unless `path` is a non-symlinked regular file."""
    with _open_regular_file(path):
        pass


def read_text(path, max_size=None):
    """Return `path`'s content decoded as UTF-8 (no newline normalization).

    Raises `UnsafeFileReadError` for anything but a non-symlinked regular file of
    at most `max_size` bytes (no cap when None) holding valid UTF-8.
    """
    with _open_regular_file(path) as (fd, st):
        if max_size is not None and st.st_size > max_size:
            raise UnsafeFileReadError(
                f"exceeds the {max_size}-byte cap (got {st.st_size} bytes)", size=st.st_size
            )
        raw = os.read(fd, st.st_size)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UnsafeFileReadError(str(exc)) from exc
