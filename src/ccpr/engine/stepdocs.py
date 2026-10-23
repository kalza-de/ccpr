"""The current step(s) of a run as a subagent needs them: which agent, which
step document to read, and what the step constrains.

A briefing written from habit can contradict the step document, and a prose
rule to consult it is only a request. `ccpr next` and the `SubagentStart`
context hook both draw on this module so the orchestrator and the subagent
see the same document path. See docs/adr/0005-team-mcp-guards-and-context-hooks.md.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from . import flow


@dataclass(frozen=True)
class StepInfo:
    id: str
    agent: str
    document: str  # path the agent can Read: relative to the project if inside it, else absolute
    constraints: list = field(default_factory=list)
    outputs: list = field(default_factory=list)
    unattended: bool = False


def _display_path(path, project_root):
    """`path` relative to `project_root` when it lies inside it (symlinks are
    not resolved, so a path through a symlink keeps its prefix), else absolute.
    """
    absolute = os.path.abspath(path)
    relative = os.path.relpath(absolute, os.path.abspath(project_root))
    if relative == os.pardir or relative.startswith(os.pardir + os.sep):
        return absolute
    return relative


def current_steps(resolved_recipe, action, project_root):
    """One `StepInfo` per step of a `flow.RunSteps` action; empty for any
    other action, or when the phase or a step is not in the recipe.
    """
    if not isinstance(action, flow.RunSteps):
        return []
    entry = resolved_recipe.entry(action.phase)
    if entry is None:
        return []
    steps_by_id = {step.id: step for step in entry.steps}
    infos = []
    for step_id in action.steps:
        step = steps_by_id.get(step_id)
        path = entry.step_paths.get(step_id)
        if step is None or path is None:
            continue
        infos.append(
            StepInfo(
                id=step_id,
                agent=step.agent,
                document=_display_path(Path(path), project_root),
                constraints=list(step.constraints or []),
                outputs=list(step.outputs or []),
                unattended=step.unattended,
            )
        )
    return infos
