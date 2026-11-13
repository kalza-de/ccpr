"""A sprint in the layout of a run that was started before the sprint moved into its own worktree: the sprint
branch checked out in the main checkout, no `sprint_worktree` record (not collected by pytest itself).

`ccpr sprint start` no longer makes this layout; a run that has it finishes the old way, and the tests of that
old way make their runs with `start_legacy_sprint`.
"""

import subprocess

from ccpr.engine import gitops, runs
from ccpr.engine import sprintrun


def start_legacy_sprint(resolution, project, run_id, *, work_items_config, project_key=None):
    """What `runs.start_sprint` did before the sprint worktree: create the next sprint, create and check out
    `sprint/<name>` from the checked-out branch, and record the sprint and that base branch in the run.
    """
    run_state = runs.load_run(project, run_id)
    if run_state.sprint is not None:
        return run_state
    base = sprintrun.check_main_checkout(project)
    sprint = runs._work_items_provider(project, work_items_config, project_key=project_key).create_next_sprint()
    subprocess.run(
        ["git", "-C", str(project), "checkout", "-q", "-b", gitops.sprint_branch(sprint.name)],
        check=True,
        capture_output=True,
    )
    return runs.update(project, run_id, "sprint", f"sprint: {sprint.name}", sprint=sprint.name, sprint_base=base)
