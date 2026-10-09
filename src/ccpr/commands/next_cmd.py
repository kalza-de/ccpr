"""`ccpr next` -- the next action for the current run, concisely (same
computation as `ccpr status`, without the surrounding context).
"""

import argparse
import json

from ..engine import flow, runs as runs_mod, stepdocs
from . import context, render


@context.guarded("ccpr next")
def run(argv, ccpr_root):
    parser = argparse.ArgumentParser(prog="ccpr next")
    context.add_global_flags(parser)
    args = parser.parse_args(argv)

    ctx = context.build_context(ccpr_root, project=args.project)
    run_id = context.resolve_run_id(ctx, args.run)
    run_state = runs_mod.load_run(ctx.project_root, run_id)
    if run_state.status != "open":
        raise runs_mod.RunNotOpenError(f"run {run_id!r} is {run_state.status!r}, not open")
    with context.explaining_drift(run_state, ctx.ccpr_root):
        resolved = ctx.resolution.recipe(run_state.recipe)
        if resolved is None:
            raise runs_mod.RecipeNotFoundError(f"unknown recipe {run_state.recipe!r} for run {run_id!r}")
        action = flow.next_action(resolved, run_state)

    entry = resolved.entry(run_state.phase)
    step_agents = {step.id: step.agent for step in entry.steps} if entry is not None else {}

    step_infos = stepdocs.current_steps(resolved, action, ctx.project_root)

    if args.json:
        print(json.dumps({"run": run_id, **render.action_to_dict(action, step_agents, step_infos)}, indent=2))
    else:
        print(render.action_summary(action, step_agents, step_infos))

    return context.EXIT_OK
