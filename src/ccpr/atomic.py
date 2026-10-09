"""The one crash-safe text-file writer (run state, work items, config,
credentials, `ccpr init`'s mutators).

Writes a uniquely-named sibling temp file, fsyncs it, then `os.replace()`s it
over the target: a reader never sees a partial file, a crash leaves the
original intact, and concurrent writers (the temp name carries the pid and a
UUID) cannot clobber each other's temp file. The `.tmp` suffix is load-bearing:
`engine.runs` skips such files when listing run state.
"""

import os
import uuid
from pathlib import Path


def write_atomic(path, text, *, encoding="utf-8", mode=None):
    """Write `text` (or raw bytes) to `path` atomically, creating parent directories.

    `mode` (default 0o666, i.e. umask-governed) is applied at creation via
    `os.open()` rather than a later `chmod()`, so a secrets file is never on
    disk with looser permissions.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666 if mode is None else mode)
    try:
        binary = isinstance(text, bytes)
        with os.fdopen(fd, "wb" if binary else "w", **({} if binary else {"encoding": encoding})) as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def create_exclusive(path, text, *, encoding="utf-8"):
    """Create `path` with `text` only if it does not exist yet; `False` if it does
    (also for the loser of a race between two creators). The text goes to a
    temp file first and is hard-linked into place, so a killed process never
    leaves an empty or partial `path`. Like `write_atomic()` it does not fsync
    the directory: after a power loss the new link may be gone (the creator
    must then simply create again). `OSError` if the filesystem cannot
    hard-link; the temp file is removed either way.
    """
    path = Path(path)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    write_atomic(tmp_path, text, encoding=encoding)
    try:
        os.link(tmp_path, path)
    except FileExistsError:
        return False
    finally:
        tmp_path.unlink(missing_ok=True)
    return True


def write_atomic_then(path, text, after, **kwargs):
    """`write_atomic()`, then `after()`. If `after()` fails or is interrupted the
    previous content is written back (or a new file removed) and the error is
    re-raised: nothing has happened. A failing restore never hides that error.
    """
    path = Path(path)
    try:
        previous = path.read_bytes()
    except FileNotFoundError:
        previous = None
    write_atomic(path, text, **kwargs)
    try:
        after()
    except BaseException:
        try:
            if previous is None:
                path.unlink(missing_ok=True)
            else:
                write_atomic(path, previous.decode("utf-8"), **kwargs)
        except Exception:  # noqa: BLE001 -- never hide the original error
            pass
        raise
