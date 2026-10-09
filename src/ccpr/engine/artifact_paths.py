"""Project-relative artifact paths shared by the gate (`artifact` criteria) and
`flow.step_done` (a step's declared `outputs:`): one place that says how
`{run}`/`{phase}`/`{iteration}` expand and what a legal project path is.
"""

from pathlib import Path


def resolve_project_path(project_root, path_str):
    """Validate `path_str` is project-relative and doesn't escape the project root
    (absolute path, `..` or symlink).

    Returns `(resolved_path, None)` or `(None, error)`. The gate
    opens exactly this resolved path, so the open can't diverge from the
    validated one.
    """
    candidate = Path(path_str)
    if candidate.is_absolute():
        return None, f"{path_str}: absolute paths are not allowed"

    project_root_resolved = Path(project_root).resolve()
    try:
        full = (project_root_resolved / candidate).resolve()
    except (OSError, ValueError) as exc:
        return None, f"{path_str}: could not resolve: {exc}"
    try:
        full.relative_to(project_root_resolved)
    except ValueError:
        return None, f"{path_str}: escapes the project root"
    return full, None


def substitute_placeholders(path_str, run_state):
    """Expand `{run}`/`{phase}`/`{iteration}` in an artifact `path`. Plain
    `str.replace()`, not `str.format()`, so an unrelated `{` can't raise.
    """
    if run_state is None:
        return path_str
    return (
        path_str.replace("{run}", run_state.run)
        .replace("{phase}", run_state.phase)
        .replace("{iteration}", str(run_state.iteration))
    )
