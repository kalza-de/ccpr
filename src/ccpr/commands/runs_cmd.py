"""`ccpr runs` -- list open runs, start a new one, select one for the current
session, bind the work item of a `work_item.mode: later` run, abandon one, or upgrade one
to the ccpr checkout as it is now.

There is deliberately no `runs close`: a run closes only through the gate's
definition-of-done pass (`ccpr gate`) or an abort decision (`ccpr decide ...
abort`); a direct close would be a raw state-setter this CLI must not expose.
`runs abandon` is the human-only exception: it ends a run without completing
it and removes a run file that no longer loads, but sets no field to a value of
the caller's choosing. `runs upgrade` is the human-only confirmation after the ccpr
checkout moved since a run started; it pins the current checkout, not a value
the caller picks. See docs/adr/0004-run-state-flow-and-gate-engine.md.
"""

import dataclasses
import json
import sys

from ..engine import runs as runs_mod
from ..engine import session as session_mod
from ..engine import workitems
from ..sessionid import UnsafeSessionId
from . import context, render


def build_parser():
    return context.build_group_parser(
        "ccpr runs",
        "Without a subcommand: list the open runs. A run is closed by the gate (`ccpr gate`) or an abort "
        "decision (`ccpr decide`); `abandon` is the human-only way out, `upgrade` the human-only way to "
        "continue a run after the ccpr checkout moved.",
        SUBCOMMANDS,
        default=context.Subcommand(None, None, context.add_global_flags, _run_list),
    )


@context.guarded("ccpr runs")
def run(argv, ccpr_root):
    return context.run_group(build_parser(), argv, ccpr_root)


def _run_list(args, ccpr_root):
    ctx = context.build_context(ccpr_root, project=args.project)
    result = runs_mod.list_open(ctx.project_root)

    if args.json:
        payload = {
            "open": [dataclasses.asdict(r) for r in result.runs],
            "issues": [issue.format() for issue in result.issues],
        }
        print(json.dumps(payload, indent=2))
    else:
        if not result.runs:
            print("no open runs")
        for r in result.runs:
            print(render.run_summary_line(r))
        for issue in result.issues:
            context.print_notice("issue", issue.format())

    return context.EXIT_OK


def _configure_start(parser):
    context.add_global_flags(parser)
    parser.add_argument("recipe", metavar="<recipe>")
    parser.add_argument("--work-item", metavar="<id>", dest="work_item")
    parser.add_argument("--milestone", metavar="<name>", dest="milestone")
    parser.add_argument("--at-phase", metavar="<phase>", dest="at_phase")
    parser.add_argument("--iteration", type=int, dest="iteration")
    parser.add_argument("--reason", metavar="<text>")


def _run_start(args, ccpr_root):
    ctx = context.build_context(ccpr_root, project=args.project)
    work_items_config = ctx.config.work_items if ctx.config is not None else None

    run_state = runs_mod.start(
        ctx.resolution,
        args.recipe,
        ctx.project_root,
        ctx.ccpr_root,
        work_item=args.work_item,
        milestone=args.milestone,
        work_items_config=work_items_config,
        start_phase=args.at_phase,
        start_iteration=args.iteration,
        reason=args.reason,
    )
    if ctx.session_id:
        try:
            session_mod.bind(ctx.project_root, ctx.session_id, run_state.run)
        except UnsafeSessionId as exc:
            context.print_warning("ccpr runs start", f"could not bind session: {exc}")

    if args.work_item is not None:
        _print_login_hint("ccpr runs start", ctx.project_root, work_items_config)

    if args.json:
        print(json.dumps(dataclasses.asdict(run_state), indent=2))
    else:
        print(f"started {render.run_summary_line(run_state)}")

    return context.EXIT_OK


def _print_login_hint(prog, project_root, work_items_config):
    """After a start or bind that assigned a work item: the login hint, if any."""
    try:
        provider = workitems.get_provider(project_root, work_items_config)
    except workitems.WorkItemError:
        return
    context.print_login_hint(prog, provider)


def _configure_bind(parser):
    context.add_global_flags(parser)
    parser.add_argument("work_item", metavar="<item-id>")


def _run_bind(args, ccpr_root):
    ctx = context.build_context(ccpr_root, project=args.project)
    run_id = context.resolve_run_id_for_change(ctx, args.run)
    work_items_config = ctx.config.work_items if ctx.config is not None else None

    run_state = runs_mod.bind_work_item(
        ctx.resolution,
        ctx.project_root,
        run_id,
        args.work_item,
        work_items_config=work_items_config,
    )
    _print_login_hint("ccpr runs bind", ctx.project_root, work_items_config)

    if args.json:
        print(json.dumps(dataclasses.asdict(run_state), indent=2))
    else:
        print(f"bound {args.work_item} to {render.run_summary_line(run_state)}")

    return context.EXIT_OK


def _configure_select(parser):
    context.add_global_flags(parser)
    parser.add_argument("run_id", metavar="<run-id>")


def _run_select(args, ccpr_root):
    ctx = context.build_context(ccpr_root, project=args.project)
    if not ctx.session_id:
        print(
            "ccpr runs select: error: CCPR_SESSION_ID is not set -- nothing to bind this run to",
            file=sys.stderr,
        )
        return context.EXIT_USAGE_ERROR

    session_mod.bind(ctx.project_root, ctx.session_id, args.run_id)

    if args.json:
        print(json.dumps({"run": args.run_id, "session": ctx.session_id}, indent=2))
    else:
        print(f"bound session to {args.run_id}")

    return context.EXIT_OK


def _configure_abandon(parser):
    context.add_global_flags(parser)
    parser.add_argument("target", metavar="<run>", help="the run id")
    parser.add_argument("--reason", metavar="<text>", required=True, help="why the run ends (recorded in the commit)")


def _run_abandon(args, ccpr_root):
    ctx = context.build_context(ccpr_root, project=args.project)
    work_items_config = ctx.config.work_items if ctx.config is not None else None
    outcome = runs_mod.abandon(ctx.project_root, args.target, args.reason, work_items_config=work_items_config)

    if outcome.closed:
        print(f"abandoned {args.target}")
        return context.EXIT_OK
    print(f"deleted the run file of {args.target}")
    if outcome.work_item is not None:
        context.print_notice(
            "ccpr runs abandon",
            f"the tracker was not touched -- if work item {outcome.work_item} is still in-progress for this run, "
            f"run `ccpr item set {outcome.work_item} --state open`",
        )
    return context.EXIT_OK


def _run_upgrade(args, ccpr_root):
    ctx = context.build_context(ccpr_root, project=args.project)
    run_id = context.resolve_run_id(ctx, args.run)

    upgraded = runs_mod.upgrade_ccpr(ctx.resolution, ctx.project_root, run_id, ctx.ccpr_root)

    if args.json:
        print(json.dumps(dataclasses.asdict(upgraded), indent=2))
    else:
        print(f"upgraded {render.run_summary_line(upgraded)} to ccpr {upgraded.ccpr_ref[:12]}")
    return context.EXIT_OK


SUBCOMMANDS = (
    context.Subcommand("start", "start a run of a recipe and bind this session to it", _configure_start, _run_start),
    context.Subcommand("select", "bind this session to an open run", _configure_select, _run_select),
    context.Subcommand("bind", "bind the work item of a run started with `work_item.mode: later`", _configure_bind, _run_bind),
    context.Subcommand(
        "abandon",
        "end a run without completing it (human only): an open run is closed like an abort and its work item goes back to open, a run file that no longer loads is deleted",
        _configure_abandon,
        _run_abandon,
    ),
    context.Subcommand(
        "upgrade",
        "continue a run under the current ccpr checkout (human only): re-pins its ccpr_ref and recipe_version",
        context.add_global_flags,
        _run_upgrade,
    ),
)
