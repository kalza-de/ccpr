"""Find the phase of the run bound to a hook payload's session: the step the
team guard uses. Fails closed: every inconsistency (unsafe session id,
no project root (none given, not a git repository, a submodule), bound run file unreadable or invalid,
unresolvable recipe, unknown phase) raises `BoundPhaseBlock` with the reason the
guard reports.

A session with no usable binding is unbound, not an error: no binding, a binding
to a missing run file or to a closed run (see `session.bound_open_run()`). The
guards decide what unbound means; this module never deletes a stale binding.
"""

from dataclasses import dataclass

from ..engine import gitops, runs, session
from ..legacy_layout import legacy_local_dir_message
from ..resolver import ConfigLoad, ResolvedPhaseEntry, ResolvedRecipe, Resolution, resolve_project
from ..schema.run import RunState
from ..sessionid import UnsafeSessionId, sanitize_session_id
from .payload import get_session_id, project_root_from_payload


class BoundPhaseBlock(Exception):
    """The bound run's phase could not be determined; `str(exc)` is the block reason."""


@dataclass(frozen=True)
class BoundPhase:
    run_state: RunState
    resolved: ResolvedRecipe
    entry: ResolvedPhaseEntry
    config_load: ConfigLoad
    resolution: Resolution


def load_bound_phase(payload, *, data_root, env):
    """The `BoundPhase` of the run bound to the payload's session, or `None` if the
    session is unbound (callers decide what that means). Raises `BoundPhaseBlock`.
    """
    try:
        session_id = sanitize_session_id(get_session_id(payload))
    except UnsafeSessionId as exc:
        raise BoundPhaseBlock(f"unsafe session_id: {exc}") from exc

    try:
        project_root = project_root_from_payload(payload, env)
    except gitops.ProjectRootError as exc:
        raise BoundPhaseBlock(f"could not determine the project root: {exc}") from exc

    try:
        run_state = session.bound_open_run(project_root, session_id)
    except runs.RunFileError as exc:
        raise BoundPhaseBlock(f"the run bound to this session could not be loaded: {exc}") from exc
    if run_state is None:
        return None
    run_id = run_state.run

    legacy_message = legacy_local_dir_message(project_root)
    if legacy_message is not None:
        raise BoundPhaseBlock(legacy_message)

    config_load, resolution = resolve_project(data_root, project_root)
    resolved = resolution.recipe(run_state.recipe)
    if resolved is None:
        reason = f"recipe {run_state.recipe!r} (used by run {run_id!r}) could not be resolved"
        if config_load.error:
            reason += f" -- {config_load.error}"
        raise BoundPhaseBlock(reason)

    entry = resolved.entry(run_state.phase)
    if entry is None:
        raise BoundPhaseBlock(f"phase {run_state.phase!r} is not part of recipe {run_state.recipe!r}")
    return BoundPhase(run_state, resolved, entry, config_load, resolution)
