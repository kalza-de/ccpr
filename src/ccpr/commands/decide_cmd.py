"""`ccpr decide <decision-id> <option> [--item <id> ...]` -- resolve an open
`Decision`.

`--item` (an existing open work item, created beforehand) is only meaningful
for the `pass-with-conditions` option of a gate decision.
"""

import argparse
import json
import sys

from ..engine import gate as gate_mod, runs as runs_mod
from . import context

@context.guarded("ccpr decide")
def run(argv, ccpr_root):
    parser = argparse.ArgumentParser(prog="ccpr decide")
    context.add_global_flags(parser)
    parser.add_argument("decision_id", metavar="<decision-id>")
    parser.add_argument("option", metavar="<option>")
    parser.add_argument("--item", action="append", default=[], metavar="<id>", dest="items")
    args = parser.parse_args(argv)

    if args.items and args.option != "pass-with-conditions":
        print(
            "ccpr decide: error: --item is only valid for "
            "'decide <gate-decision-id> pass-with-conditions'",
            file=sys.stderr,
        )
        return context.EXIT_USAGE_ERROR

    ctx = context.build_context(ccpr_root, project=args.project)
    run_id = context.resolve_run_id_for_change(ctx, args.run)
    try:
        outcome = gate_mod.decide(
            ctx.resolution,
            ctx.project_root,
            run_id,
            args.decision_id,
            args.option,
            items=args.items,
            config=ctx.config,
        )
    except gate_mod.PassWithConditionsRequiresConditionsError as exc:
        context.print_error("ccpr decide", exc)
        return context.EXIT_USAGE_ERROR
    run_state = outcome.run_state

    closed, phase = _closed_and_phase(ctx.project_root, run_id, run_state)
    payload = {
        "run": run_id,
        "decision": args.decision_id,
        "choice": args.option,
        "closed": closed,
        "phase": phase,
    }

    if args.json:
        print(json.dumps(payload, indent=2))
    elif closed:
        print(f"run {run_id} closed")
    else:
        print(f"decision {args.decision_id!r} -> {args.option!r}; now at phase {phase!r}")

    return context.EXIT_OK


def _closed_and_phase(project_root, run_id, run_state):
    """`DecideOutcome.run_state` is `None` both for an aborted run and for a
    pass-with-conditions that closed the DoD, so re-read the run file to tell
    "closed" from "still open".
    """
    if run_state is not None:
        return False, run_state.phase
    reloaded = runs_mod.load_run(project_root, run_id)
    if reloaded.status != "open":
        return True, None
    return False, reloaded.phase
