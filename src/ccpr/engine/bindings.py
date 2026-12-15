"""Session -> run binding store: which run a Claude Code session is on.

The binding is local state stored under the git common dir
(`ccpr/sessions/<session id>`), never in the working tree, so it is never
committed. Two sessions can be bound to two different runs. This module only
reads bindings and removes them by run and knows nothing about run files, so
`runs` can use it when a run closes; `session.bind()` and
`session.bound_open_run()` (which look at the run) sit on top.

`session_id` comes from a hook payload and is untrusted; every function
sanitizes it via `ccpr.sessionid.sanitize_session_id()` before using it as
a path component.
"""

from ..sessionid import UnsafeSessionId, sanitize_session_id
from . import gitops

_SESSIONS_SUBDIR = ("ccpr", "sessions")
_RUN_SESSIONS_SUBDIR = ("ccpr", "run-sessions")


def binding_dir(project_root):
    directory = gitops.common_dir(project_root)
    for part in _SESSIONS_SUBDIR:
        directory = directory / part
    return directory


def unbind_run(project_root, run_id):
    """Remove every binding that points at `run_id`, whichever session holds it.

    Called when a run closes. Only regular files are touched: a symlink or
    anything else in the sessions dir is not a binding this module wrote.
    """
    directory = binding_dir(project_root)
    if not directory.is_dir():
        return
    for path in directory.iterdir():
        if path.is_symlink() or not path.is_file():
            continue
        try:
            bound = path.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            continue
        if bound == run_id:
            path.unlink(missing_ok=True)


def bound_run(project_root, session_id):
    """The run id bound to `session_id`, or `None` if no binding exists.

    Raw and read-only: it never deletes a binding and does not check the run.
    The binding may be stale (run file missing or run closed); guards and
    context hooks use `session.bound_open_run()`, which treats that as unbound.
    """
    safe_id = sanitize_session_id(session_id)
    path = binding_dir(project_root) / safe_id
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8").strip()


def run_sessions_dir(project_root, run_id):
    """Where the sessions that served `run_id` are recorded (`ccpr/run-sessions/<run id>/`), local like the
    bindings. `run_id` is checked with the session-id allowlist, which a run id satisfies, so it cannot leave
    the directory.
    """
    directory = gitops.common_dir(project_root)
    for part in _RUN_SESSIONS_SUBDIR:
        directory = directory / part
    return directory / sanitize_session_id(run_id)


def recorded_sessions(project_root, run_id):
    """The ids of the sessions `session.record_session()` recorded for `run_id`, sorted. Unlike a binding, a record stays
    after the run closes. Names that are not safe session ids and anything but a regular file are skipped.
    """
    directory = run_sessions_dir(project_root, run_id)
    if not directory.is_dir():
        return []
    recorded = []
    for path in directory.iterdir():
        if path.is_symlink() or not path.is_file():
            continue
        try:
            recorded.append(sanitize_session_id(path.name))
        except UnsafeSessionId:
            continue
    return sorted(recorded)
