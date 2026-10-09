"""`ccpr sprint` -- start the sprint of the current iteration of a
`repeat: per-sprint` phase, list the project's sprints, or name the next item
to build.

`start` is an engine transition (it changes the run file), which only the
orchestrator in the main session runs; `list` and `next-item` are read-only. `run`
is the sprint runner (`ccpr.engine.sprintrun`): human-started, long-running.
"""

import contextlib
import dataclasses
import json
import signal
import sys

from ..engine import runs as runs_mod
from ..engine import sprintitems, sprintrun, workitems
from ..errors import EngineError
from ..text_safety import sanitize_for_terminal
from . import context


def build_parser():
    return context.build_group_parser("ccpr sprint", None, SUBCOMMANDS)


@context.guarded("ccpr sprint")
def run(argv, ccpr_root):
    return context.run_group(build_parser(), argv, ccpr_root)


def _project_key(ctx):
    project = ctx.config.project if ctx.config is not None else None
    return project.key if project is not None else None


def _run_start(args, ccpr_root):
    ctx = context.build_context(ccpr_root, project=args.project)
    run_id = context.resolve_run_id_for_change(ctx, args.run)
    work_items_config = ctx.config.work_items if ctx.config is not None else None

    run_state = runs_mod.start_sprint(
        ctx.resolution,
        ctx.project_root,
        run_id,
        work_items_config=work_items_config,
        project_key=_project_key(ctx),
    )
    if args.json:
        print(json.dumps(dataclasses.asdict(run_state), indent=2))
    else:
        print(f"{sanitize_for_terminal(run_state.sprint)} (run {run_state.run}, iteration {run_state.iteration})")
    return context.EXIT_OK


def _run_list(args, ccpr_root):
    ctx = context.build_context(ccpr_root, project=args.project)
    if ctx.config is None:
        raise context.UsageError("no ccpr.config.yml found -- work_items.provider is not configured")
    provider = workitems.get_provider(ctx.project_root, ctx.config.work_items, project_key=_project_key(ctx))
    sprints = provider.list_sprints()
    if args.json:
        print(json.dumps([dataclasses.asdict(s) for s in sprints], indent=2))
    else:
        print(f"{len(sprints)} sprint(s)")
        for sprint in sprints:
            print(f"  {sanitize_for_terminal(sprint.name)}")
    return context.EXIT_OK


def _item_summary(item):
    fields = item.fields
    return {"id": fields.id, "title": fields.title, "type": fields.type, "priority": fields.priority}


def _run_next_item(args, ccpr_root):
    ctx = context.build_context(ccpr_root, project=args.project)
    if ctx.config is None:
        raise context.UsageError("no ccpr.config.yml found -- work_items.provider is not configured")
    run_id = context.resolve_run_id(ctx, args.run)
    sprint = runs_mod.load_run(ctx.project_root, run_id).sprint
    if sprint is None:
        raise EngineError(f"run {run_id!r} has no sprint for this iteration -- start one with `ccpr sprint start`")
    provider = workitems.get_provider(ctx.project_root, ctx.config.work_items, project_key=_project_key(ctx))

    result = sprintitems.next_item(provider, sprint)
    if args.json:
        print(
            json.dumps(
                {
                    "sprint": sprint,
                    "item": _item_summary(result.item) if result.item is not None else None,
                    "remaining": [dataclasses.asdict(waiting) for waiting in result.remaining],
                },
                indent=2,
            )
        )
    else:
        if result.item is not None:
            fields = result.item.fields
            print(
                f"next: {sanitize_for_terminal(fields.id)} [{fields.type}/{fields.priority}] "
                f"{sanitize_for_terminal(fields.title)}"
            )
        else:
            print(f"nothing pickable in {sanitize_for_terminal(sprint)}")
        for waiting in result.remaining:
            print(f"  {sanitize_for_terminal(waiting.id)} [{waiting.state}] {sanitize_for_terminal(waiting.reason)}")
    return context.EXIT_OK if result.item is not None else context.EXIT_NOTHING_TO_DO


EXIT_INTERRUPTED = 130  # the shell's convention for "ended by SIGINT"


@contextlib.contextmanager
def _terminate_like_ctrl_c():
    """SIGTERM and SIGHUP take the same cleanup path as Ctrl-C (the running
    session is killed, the summary still prints), for the length of the run.
    """

    def raise_interrupt(signum, frame):
        raise KeyboardInterrupt

    previous = {sig: signal.signal(sig, raise_interrupt) for sig in (signal.SIGTERM, signal.SIGHUP)}
    try:
        yield
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def _configure_run(parser):
    # No `--json`: the runner prints only a plain summary, so the flag would be advertised and ignored.
    parser.add_argument("--project", metavar="<dir>", help="project root (default: auto-detected)")
    parser.add_argument("--run", metavar="<run-id>", help="run id to act on (default: auto-selected)")
    parser.add_argument(
        "--timeout",
        type=float,
        default=sprintrun.DEFAULT_TIMEOUT_SECONDS,
        metavar="<seconds>",
        help="kill a session that runs longer than this (default: %(default)s)",
    )


def _print_run_summary(result):
    print(f"sprint run: {len(result.done)} done, {len(result.parked)} parked")
    for item_id in result.done:
        print(f"  done   {sanitize_for_terminal(item_id)}")
    for item_id, reason in result.parked:
        print(f"  parked {sanitize_for_terminal(item_id)}: {sanitize_for_terminal(reason)}")
    for item_id, what in result.closed:
        print(f"  ended  {sanitize_for_terminal(item_id)}: {sanitize_for_terminal(what)}")
    if result.stopped is not None:
        print(f"stopped: {sanitize_for_terminal(result.stopped)}")
        if result.interrupted_item is not None:
            print(
                f"interrupted while working on {sanitize_for_terminal(result.interrupted_item)}: it is left as the "
                "session left it (usually in-progress); a human must look"
            )
    elif result.step_done:
        print("the step is done")


def _run_run(args, ccpr_root):
    if args.timeout <= 0:
        raise context.UsageError("--timeout must be positive")
    ctx = context.build_context(ccpr_root, project=args.project)
    if ctx.config is None:
        raise context.UsageError("no ccpr.config.yml found -- work_items.provider is not configured")
    run_id = context.resolve_run_id_for_change(ctx, args.run)
    claude_bin = sprintrun.find_claude()
    with _terminate_like_ctrl_c():
        result = sprintrun.run_sprint(
            ctx.resolution, ctx.project_root, run_id,
            lambda: workitems.get_provider(ctx.project_root, ctx.config.work_items, project_key=_project_key(ctx)),
            claude_bin=claude_bin, timeout=args.timeout,
            test_command=(ctx.config.commands or {}).get("tests"),
        )
    _print_run_summary(result)
    sys.stdout.flush()
    if result.interrupted:
        return EXIT_INTERRUPTED
    return context.EXIT_OK if result.ok else context.EXIT_ENGINE_ERROR


SUBCOMMANDS = (
    context.Subcommand("start", "start the sprint of the current iteration of a `repeat: per-sprint` phase", context.add_global_flags, _run_start),
    context.Subcommand("list", "list the project's sprints", context.add_global_flags, _run_list),
    context.Subcommand(
        "run",
        "human only: run the sprint's `unattended` step, one headless session per pickable item",
        _configure_run,
        _run_run,
    ),
    context.Subcommand(
        "next-item",
        "the next pickable item of the sprint (ready, dependencies done); exit 3 and the reasons if none",
        context.add_global_flags,
        _run_next_item,
    ),
)
