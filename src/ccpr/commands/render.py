"""Rendering helpers shared by the engine CLI commands: `ccpr.engine.flow`
actions and `ccpr.engine.gate` reports as a JSON-safe dict or a short line.

Plain dataclasses (`RunState`, `GateReport`) use `dataclasses.asdict()`; the
action classes are a closed union and get an explicit mapping.
"""

import dataclasses

from ..engine import flow
from ..text_safety import sanitize_for_terminal


def action_to_dict(action, step_agents=None, step_infos=None):
    """A JSON-safe `{"type": ..., ...}` dict for any `flow` action.

    `step_agents` (`{step_id: agent}`) is optional context `RunSteps` lacks;
    when given, a `run_steps` payload gets an `"agents"` key so a step for the
    reserved `"orchestrator"` agent is distinct from one needing a subagent.
    `step_infos` (`ccpr.engine.stepdocs.StepInfo` list) adds `"unattended"` (the ids
    of steps that declare it, only if any), `"documents"`
    (step id -> path to read first) and `"constraints"` (step id -> rules, only
    for steps that declare any) so the orchestrator can hand them to the subagent.
    """
    if isinstance(action, flow.RunSteps):
        payload = {"type": "run_steps", "phase": action.phase, "steps": list(action.steps)}
        if step_agents is not None:
            payload["agents"] = {step_id: step_agents.get(step_id, "?") for step_id in action.steps}
        if step_infos is not None:
            payload["documents"] = {info.id: info.document for info in step_infos}
            payload["constraints"] = {info.id: info.constraints for info in step_infos if info.constraints}
            unattended = [info.id for info in step_infos if info.unattended]
            if unattended:
                payload["unattended"] = unattended
        return payload
    if isinstance(action, flow.RecordOutcome):
        return {"type": "record_outcome", "phase": action.phase, "options": list(action.options)}
    if isinstance(action, flow.GateDue):
        return {"type": "gate_due", "phase": action.phase}
    if isinstance(action, flow.DecisionPending):
        return {"type": "decision_pending", "decision": dataclasses.asdict(action.decision)}
    if isinstance(action, flow.DodDue):
        return {"type": "dod_due", "recipe": action.recipe}
    raise TypeError(f"unsupported action type: {action!r}")  # pragma: no cover -- exhaustive union


def action_summary(action, step_agents=None, step_infos=None):
    """One-line human-readable summary of a `flow` action; `step_agents` and
    `step_infos` as in `action_to_dict()` (a step then shows its document path).
    """
    if isinstance(action, flow.RunSteps):
        documents = {info.id: info.document for info in step_infos or []}
        unattended = {info.id for info in step_infos or [] if info.unattended}
        steps = []
        for step_id in action.steps:
            details = [step_agents.get(step_id, "?")] if step_agents is not None else []
            if step_id in documents:
                details.append(documents[step_id])
            if step_id in unattended:
                details.append("unattended")
            steps.append(f"{step_id} ({', '.join(details)})" if details else step_id)
        return f"run step(s) in phase {action.phase!r}: {', '.join(steps)}"
    if isinstance(action, flow.RecordOutcome):
        return f"record an outcome for phase {action.phase!r}: one of {', '.join(action.options)}"
    if isinstance(action, flow.GateDue):
        return f"phase {action.phase!r}'s gate is due"
    if isinstance(action, flow.DecisionPending):
        return f"decision pending: {action.decision.id} -- {action.decision.question}"
    if isinstance(action, flow.DodDue):
        return f"the definition of done for {action.recipe!r} is due"
    raise TypeError(f"unsupported action type: {action!r}")  # pragma: no cover -- exhaustive union


def run_summary_line(run_state):
    return f"{run_state.run}  {run_state.recipe}@{run_state.recipe_version}  phase={run_state.phase} iteration={run_state.iteration}"


def gate_report_to_dict(report):
    return dataclasses.asdict(report)


def criterion_line(criterion):
    # `detail` can carry a work item title verbatim, so sanitize it here, the
    # one human-readable print site (--json escapes via json.dumps).
    judge = f" judge={criterion.judge}" if criterion.judge else ""
    # A `workitems` detail may be several rows (the verdict per story); the
    # engine escapes control characters in the tracker text it puts into them,
    # and every row is sanitized again here. Any other type stays one line.
    if criterion.type == "workitems":
        first, *rows = (sanitize_for_terminal(row) for row in criterion.detail.split("\n"))
    else:
        first, rows = sanitize_for_terminal(criterion.detail), []
    header = f"[{criterion.status}] {criterion.id} ({criterion.type}){judge}: {first}"
    return "\n".join([header, *(f"    {row}" for row in rows)])
