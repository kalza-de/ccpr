"""`ccpr runs` -- list open runs, start a new one, select one for the current
session, bind the work item of a `work_item.mode: later` run, or abandon one.

There is deliberately no `runs close`: a run closes only through the gate's
definition-of-done pass (`ccpr gate`) or an abort decision (`ccpr decide ...
abort`); a direct close would be a raw state-setter this CLI must not expose.
`runs abandon` is the human-only exception: it ends a run without completing
it and removes a run file that no longer loads, but sets no field to a value of
the caller's choosing. See docs/adr/0004-run-state-flow-and-gate-engine.md.
"""

import json
import sys

from ..engine import runs as runs_mod
from ..engine import session as session_mod
from ..engine import landing, workitems, worktrees
from ..sessionid import UnsafeSessionId
from ..text_safety import sanitize_for_terminal
from . import context, render


def build_parser():
    return context.build_group_parser(
        "ccpr runs",
        "Without a subcommand: list the open runs. A run is closed by the gate (`ccpr gate`) or an abort "
        "decision (`ccpr decide`); `abandon` is the human-only way out.",
        SUBCOMMANDS,
        default=context.Subcommand(None, None, context.add_global_flags, _run_list),
    )


@context.guarded("ccpr runs")
def run(argv):
    return context.run_group(build_parser(), argv)


def _run_list(args):
    ctx = context.build_context(project=args.project)
    result = runs_mod.list_open(ctx.project_root)

    if args.json:
        payload = {
            "open": [render.run_view(r, ctx.project_root) for r in result.runs],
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


def _run_start(args):
    ctx = context.build_context(project=args.project)
    context.check_installed_version_against_pin(ctx, "ccpr runs start")
    work_items_config = ctx.config.work_items if ctx.config is not None else None

    setup_command = (ctx.config.commands or {}).get("setup") if ctx.config is not None else None

    run_state = runs_mod.start(
        ctx.resolution,
        args.recipe,
        ctx.project_root,
        work_item=args.work_item,
        milestone=args.milestone,
        work_items_config=work_items_config,
        start_phase=args.at_phase,
        start_iteration=args.iteration,
        reason=args.reason,
        setup_command=setup_command,
    )
    if ctx.session_id:
        try:
            session_mod.bind(ctx.project_root, ctx.session_id, run_state.run)
        except UnsafeSessionId as exc:
            context.print_warning("ccpr runs start", f"could not bind session: {exc}")

    if args.work_item is not None:
        _print_login_hint("ccpr runs start", ctx.project_root, work_items_config)

    warning = _no_setup_warning(ctx.project_root, run_state) if setup_command is None else None
    if args.json:
        view = render.run_view(run_state, ctx.project_root)
        if warning is not None:
            view["warning"] = warning
        print(json.dumps(view, indent=2))
    else:
        print(f"started {render.run_summary_line(run_state)}")
        if run_state.worktree:
            print(
                f"worktree: {sanitize_for_terminal(str(worktrees.run_worktree_path(ctx.project_root, run_state.run)))}"
            )
        if warning is not None:
            context.print_warning("ccpr runs start", warning)

    return context.EXIT_OK


def _no_setup_warning(project_root, run_state):
    """The warning for a run in a worktree that `commands.setup` did not prepare, else `None`."""
    if not run_state.worktree:
        return None
    path = worktrees.run_worktree_path(project_root, run_state.run)
    return (
        f"the worktree {path} has no environment of its own: this project has no commands.setup -- if its tests "
        "need one (e.g. a virtual environment), add commands.setup with `ccpr config write`"
    )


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


def _run_bind(args):
    ctx = context.build_context(project=args.project)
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
        print(json.dumps(render.run_view(run_state, ctx.project_root), indent=2))
    else:
        print(f"bound {args.work_item} to {render.run_summary_line(run_state)}")

    return context.EXIT_OK


def _configure_select(parser):
    context.add_global_flags(parser)
    parser.add_argument("run_id", metavar="<run-id>")


def _run_select(args):
    ctx = context.build_context(project=args.project)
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


def _run_land(args):
    ctx = context.build_context(project=args.project)
    run_id = context.resolve_run_id_for_change(ctx, args.run)
    run_state = runs_mod.load_run(ctx.project_root, run_id)
    if run_state.status != "open":
        raise runs_mod.RunNotOpenError(f"run {run_id!r} is {run_state.status!r}, not open")
    try:
        result = landing.land(ctx.project_root, run_state)
    except landing.LandingConflictError as exc:
        if args.json:
            print(json.dumps(exc.landing.to_dict(), indent=2))
        raise

    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    elif result.worktree is None:
        print(f"nothing to land: run {result.run} has no worktree")
    else:
        print(f"worktree: {sanitize_for_terminal(result.worktree)}")
        if result.merged:
            print(f"merged {result.integration_branch} into {result.branch}: {result.merge_commit}")
        else:
            print(f"nothing to merge: {result.integration_branch} has no change that {result.branch} lacks")
    return context.EXIT_OK


def _configure_abandon(parser):
    context.add_global_flags(parser)
    parser.add_argument("target", metavar="<run>", help="the run id")
    parser.add_argument("--reason", metavar="<text>", required=True, help="why the run ends (recorded in the commit)")


def _run_abandon(args):
    ctx = context.build_context(project=args.project)
    work_items_config = ctx.config.work_items if ctx.config is not None else None
    outcome = runs_mod.abandon(ctx.project_root, args.target, args.reason, work_items_config=work_items_config)

    if args.json:
        print(json.dumps(_abandon_payload(args.target, outcome), indent=2))
    elif outcome.closed:
        print(f"abandoned {args.target}")
        if outcome.worktree_close is not None:
            print("\n".join(landing.closure_lines(outcome.worktree_close)))
        if outcome.sprint_close is not None:
            print(render.sprint_close_line(outcome.sprint_close))
        if outcome.sprint_branches_open:
            print(render.open_sprint_branches_line(args.target, outcome.sprint_branches_open))
        if outcome.sprint_branches_error is not None:
            print(render.unchecked_sprint_branches_line(args.target, outcome.sprint_branches_error))
    else:
        print(f"deleted the run file of {args.target}")
    if not outcome.closed and outcome.work_item is not None:
        context.print_notice(
            "ccpr runs abandon",
            f"the tracker was not touched -- if work item {outcome.work_item} is still in-progress for this run, "
            f"run `ccpr item set {outcome.work_item} --state open`",
        )
    return context.EXIT_OK


def _abandon_payload(run_id, outcome):
    payload = {"run": run_id, "closed": outcome.closed}
    if outcome.closed:
        if outcome.worktree_close is not None:
            payload["worktree_close"] = outcome.worktree_close
        payload["sprint_close"] = render.sprint_close_payload(outcome.sprint_close)
        payload["sprint_branches_open"] = outcome.sprint_branches_open
        if outcome.sprint_branches_error is not None:
            payload["sprint_branches_error"] = outcome.sprint_branches_error
    else:
        payload["work_item"] = outcome.work_item
    return payload


SUBCOMMANDS = (
    context.Subcommand("start", "start a run of a recipe and bind this session to it", _configure_start, _run_start),
    context.Subcommand("select", "bind this session to an open run", _configure_select, _run_select),
    context.Subcommand(
        "bind", "bind the work item of a run started with `work_item.mode: later`", _configure_bind, _run_bind
    ),
    context.Subcommand(
        "land",
        "merge the integration branch into the run branch (`run/<run id>`, or `sprint/<name>` of a sprint in its worktree) in the run's worktree when it moved in code",
        context.add_global_flags,
        _run_land,
    ),
    context.Subcommand(
        "abandon",
        "end a run without completing it (human only): an open run is closed like an abort and its work item goes back to open (on a sprint branch it is closed on the base branch too, which is checked out then, and the work item is reset there last), a run file that no longer loads is deleted",
        _configure_abandon,
        _run_abandon,
    ),
)
