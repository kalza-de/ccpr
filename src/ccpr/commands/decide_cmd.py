"""`ccpr decide <decision-id> <option> [--item <id> ...]` -- resolve an open
`Decision`.

`--item` (an existing open work item, created beforehand) is only meaningful
for the `pass-with-conditions` option of a gate decision.
"""

import argparse
import json
import sys

from ..engine import gate as gate_mod, landing, runs as runs_mod
from ..text_safety import sanitize_for_terminal
from . import context, render


@context.guarded("ccpr decide")
def run(argv):
    parser = argparse.ArgumentParser(prog="ccpr decide")
    context.add_global_flags(parser)
    parser.add_argument("decision_id", metavar="<decision-id>")
    parser.add_argument("option", metavar="<option>")
    parser.add_argument("--item", action="append", default=[], metavar="<id>", dest="items")
    args = parser.parse_args(argv)

    if args.items and args.option != "pass-with-conditions":
        print(
            "ccpr decide: error: --item is only valid for 'decide <gate-decision-id> pass-with-conditions'",
            file=sys.stderr,
        )
        return context.EXIT_USAGE_ERROR

    ctx = context.build_context(project=args.project)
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

    if outcome.sprint_close is not None:
        closed, phase = True, None  # an abort on a sprint branch; the checkout is on the base branch now
    else:
        closed, phase = _closed_and_phase(ctx.project_root, run_id, run_state)
    payload = {
        "run": run_id,
        "decision": args.decision_id,
        "choice": args.option,
        "closed": closed,
        "phase": phase,
        "sprint_close": render.sprint_close_payload(outcome.sprint_close),
    }

    if outcome.worktree_close is not None:
        payload["worktree_close"] = outcome.worktree_close

    report = None
    if outcome.discarded is not None:
        report = discard_report(
            outcome.discarded, ctx.config.work_items.provider, worktree=outcome.worktree_close is not None
        )
        payload["discarded"] = report

    if args.json:
        print(json.dumps(payload, indent=2))
    elif report is not None:
        print(f"decision {args.decision_id!r} -> {args.option!r}")
        print("\n".join(discard_lines(report)))
        if outcome.worktree_close is not None:
            print("\n".join(landing.closure_lines(outcome.worktree_close)))
    elif closed:
        print(f"run {run_id} closed")
        if outcome.sprint_close is not None:
            print(render.sprint_close_line(outcome.sprint_close))
        if outcome.worktree_close is not None:
            print("\n".join(landing.closure_lines(outcome.worktree_close)))
    else:
        print(f"decision {args.decision_id!r} -> {args.option!r}; now at phase {phase!r}")
        if outcome.worktree_close is not None:
            print("\n".join(landing.closure_lines(outcome.worktree_close)))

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


def discard_report(discarded, provider, worktree=False):
    """What a `discard-sprint` tells the human, as data: the kept branch, the
    sprint's items the tracker already reads as `done`, and what that means for
    the configured `provider`. `worktree` is true for a sprint that was built in its own worktree:
    the engine's state, the items of the `files` provider included, was committed on the base branch all along.
    """
    base, branch = discarded.base, discarded.branch
    done_items = [{"id": item.fields.id, "title": item.fields.title} for item in discarded.done_items]
    if done_items:
        done_summary = f"{len(done_items)} item(s) of the sprint already done in the tracker:"
    else:
        done_summary = "no item of the sprint is done in the tracker"
    if provider == "youtrack":
        tracker_notes = [
            "with the youtrack provider these items stay done in the tracker; cleaning them up there is up to you"
        ]
    elif worktree:
        tracker_notes = [
            f"with the files provider these items are committed on {base!r} and keep their state; "
            "reopen what should be built again"
        ]
    else:
        tracker_notes = [
            f"with the files provider these items live on {branch} and went with it; "
            f"{base!r} shows their state from before the sprint",
            f"the sprint's entry in .ccpr-state/sprints.yml stays on {base!r} "
            "(sprint start committed it there before the branch existed)",
        ]
    return {
        "sprint": discarded.sprint,
        "branch": branch,
        "base": base,
        "branch_kept": True,
        "worktree": worktree,
        "provider": provider,
        "done_summary": done_summary,
        "done_items": done_items,
        "notes": [
            f"{branch} was kept; deleting it is up to you",
            *tracker_notes,
        ],
    }


def discard_lines(report):
    """The human-facing text of `discard_report()`; tracker text is made safe for the terminal."""
    kept, *tracker_notes = report["notes"]
    items = [f"  {item['id']}  {item['title']}" for item in report["done_items"]]
    if report["worktree"]:
        headline = (
            f"sprint {report['sprint']} discarded: its worktree was removed and {report['base']!r} "
            "got only the decision commit"
        )
    else:
        headline = f"sprint {report['sprint']} discarded: {report['base']!r} is checked out and got no new commit"
    lines = [
        headline,
        kept,
        report["done_summary"],
        *items,
        *tracker_notes,
    ]
    return [sanitize_for_terminal(line) for line in lines]
