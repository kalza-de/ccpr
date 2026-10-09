"""`ccpr step done <step-id>` and `ccpr outcome <name>` -- the two
"accumulate a fact about the current phase" commands (each one commit;
see `ccpr.engine.flow`).
"""

import argparse
import json

from ..engine import flow
from . import context


def build_step_parser():
    return context.build_group_parser("ccpr step", None, STEP_SUBCOMMANDS)


@context.guarded("ccpr step")
def run_step(argv, ccpr_root):
    return context.run_group(build_step_parser(), argv, ccpr_root)


def _configure_step_done(parser):
    context.add_global_flags(parser)
    parser.add_argument("step_id", metavar="<step-id>")


def _run_step_done(args, ccpr_root):
    ctx = context.build_context(ccpr_root, project=args.project)
    run_id = context.resolve_run_id_for_change(ctx, args.run)
    run_state = flow.step_done(ctx.resolution, ctx.project_root, run_id, args.step_id)
    if args.json:
        print(json.dumps({"run": run_state.run, "step": args.step_id, "steps_done": run_state.steps_done}, indent=2))
    else:
        print(f"step {args.step_id!r} done")

    return context.EXIT_OK


@context.guarded("ccpr outcome")
def run_outcome(argv, ccpr_root):
    parser = argparse.ArgumentParser(prog="ccpr outcome")
    context.add_global_flags(parser)
    parser.add_argument("option", metavar="<name>")
    args = parser.parse_args(argv)

    ctx = context.build_context(ccpr_root, project=args.project)
    run_id = context.resolve_run_id_for_change(ctx, args.run)
    run_state = flow.record_outcome(ctx.resolution, ctx.project_root, run_id, args.option)
    if args.json:
        print(json.dumps({"run": run_state.run, "outcome": run_state.outcome}, indent=2))
    else:
        print(f"outcome {args.option!r} recorded")

    return context.EXIT_OK


STEP_SUBCOMMANDS = (
    context.Subcommand("done", "record that a step of the current phase is done (one commit)", _configure_step_done, _run_step_done),
)
