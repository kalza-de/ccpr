"""Binding a session to a run, and reading the run a session is bound to (a
binding whose run file is missing or closed reads as unbound). The raw binding
store is `bindings`.

`session_id` comes from a hook payload and is untrusted; `bind()` sanitizes it
via `ccpr.sessionid.sanitize_session_id()` before using it as a path component.
"""

import contextlib
from datetime import datetime, timezone

from .. import atomic
from ..sessionid import UnsafeSessionId, sanitize_session_id
from . import bindings
from .bindings import binding_dir, run_sessions_dir
from .runs import RunNotFoundError, RunNotOpenError, load_run


def bind(project_root, session_id, run_id):
    """Bind `session_id` to `run_id`.

    Raises `ccpr.sessionid.UnsafeSessionId` for a malformed id,
    `RunNotFoundError` if `run_id` doesn't exist, `RunNotOpenError` if
    it exists but is already closed.
    """
    safe_id = sanitize_session_id(session_id)
    run_state = load_run(project_root, run_id)  # raises RunNotFoundError
    if run_state.status != "open":
        raise RunNotOpenError(f"run {run_id!r} is not open")

    directory = binding_dir(project_root)
    directory.mkdir(parents=True, exist_ok=True)
    atomic.write_atomic(directory / safe_id, run_id)


def record_session(project_root, session_id, run_id):
    """Keep a local note that `session_id` served `run_id`, for `ccpr runs measure`; unlike the binding it stays
    after the run closes. Call it where a session acts on a run, not where it only looks at one: binding a
    session (`bind()`) does not record. Best effort: whatever goes wrong here (an unsafe id, no hard links, a
    file where the directory belongs, a read-only git directory) never raises, and the run is then found
    through the transcripts instead. The note's text is the time of the first record and is never read.
    """
    with contextlib.suppress(OSError, NotImplementedError, UnsafeSessionId):
        safe_id = sanitize_session_id(session_id)
        directory = run_sessions_dir(project_root, run_id)
        directory.mkdir(parents=True, exist_ok=True)
        atomic.create_exclusive(directory / safe_id, datetime.now(timezone.utc).isoformat(timespec="seconds"))


def bound_run_state(project_root, session_id):
    """`(run_id, run_state)` of the run `session_id` is bound to, whatever its
    status. `run_id` is `None` without a binding; `run_state` is `None` when the
    binding's run file is missing. Raises `RunFileError`.
    """
    run_id = bindings.bound_run(project_root, session_id)
    if run_id is None:
        return None, None
    try:
        return run_id, load_run(project_root, run_id)
    except RunNotFoundError:
        return run_id, None


def bound_open_run(project_root, session_id):
    """The `RunState` of the open run `session_id` is bound to, or `None` if the
    session is unbound: no binding, a binding to a missing run file (a branch
    switch, stash or clean hides it), or to a closed run. Only a close in this
    checkout removes bindings (`runs.close()`); a binding left behind, e.g. by a
    teammate's close, is replaced by the next auto-bind.

    Read-only, so hooks can use it. Raises for a run file that exists but cannot
    be trusted: callers fail closed.
    """
    _, run_state = bound_run_state(project_root, session_id)
    if run_state is None or run_state.status != "open":
        return None
    return run_state
