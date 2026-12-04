"""`ccpr sprint` -- start the sprint of the current iteration of a
`repeat: per-sprint` phase, list the project's sprints, or name the next item
to build.

`start` is an engine transition (it changes the run file), which only the
orchestrator in the main session runs; `list` and `next-item` are read-only.
`worktree` prepares an item's worktree and runs the project's `commands.setup` in it. `run`
is the sprint runner (`ccpr.engine.sprintrun`): human-started, long-running.
"""

import contextlib
import dataclasses
import json
import os
import shutil
import signal
import sys
from pathlib import Path

from ..engine import runs as runs_mod
from ..engine import sprintitems, sprintrun, workitems, worktrees
from .. import saferead
from ..errors import EngineError
from ..text_safety import sanitize_for_terminal
from . import context, render


def build_parser():
    return context.build_group_parser("ccpr sprint", None, SUBCOMMANDS)


@context.guarded("ccpr sprint")
def run(argv):
    return context.run_group(build_parser(), argv)


def _project_key(ctx):
    project = ctx.config.project if ctx.config is not None else None
    return project.key if project is not None else None


def _run_start(args):
    ctx = context.build_context(project=args.project)
    run_id = context.resolve_run_id_for_change(ctx, args.run)
    work_items_config = ctx.config.work_items if ctx.config is not None else None
    setup_command = (ctx.config.commands or {}).get("setup") if ctx.config is not None else None

    run_state = runs_mod.start_sprint(
        ctx.resolution,
        ctx.project_root,
        run_id,
        work_items_config=work_items_config,
        project_key=_project_key(ctx),
        setup_command=setup_command,
    )
    warning = (
        worktrees.no_setup_warning(ctx.project_root, run_state.run)
        if run_state.sprint_worktree and setup_command is None
        else None
    )
    if args.json:
        view = render.run_view(run_state, ctx.project_root)
        if warning is not None:
            view["warning"] = warning
        print(json.dumps(view, indent=2))
    else:
        print(f"{sanitize_for_terminal(run_state.sprint)} (run {run_state.run}, iteration {run_state.iteration})")
        if run_state.sprint_worktree:
            path = worktrees.run_worktree_path(ctx.project_root, run_state.run)
            print(f"worktree: {sanitize_for_terminal(str(path))}")
        if warning is not None:
            context.print_warning("ccpr sprint start", warning)
    return context.EXIT_OK


def _run_list(args):
    ctx = context.build_context(project=args.project)
    context.require_config(ctx)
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


def _run_next_item(args):
    ctx = context.build_context(project=args.project)
    context.require_config(ctx)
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


def _configure_worktree(parser):
    parser.add_argument("id", metavar="<id>", help="the work item id; its branch is item/<id>")
    context.add_global_flags(parser)


def _sprint_branch_of_the_run(ctx, explicit_run_id):
    """`sprint/<name>` of the selected run while its sprint lives in a worktree, else `None`: the branch of the
    main checkout is then the integration branch (a change run, or no open run at all).
    """
    try:
        run_id = context.resolve_run_id_for_change(ctx, explicit_run_id)
    except context.NothingToDoError:
        return None
    run_state = runs_mod.load_run(ctx.project_root, run_id)
    if not run_state.sprint_worktree:
        return None
    worktrees.require_current_location(ctx.project_root, run_id)
    return worktrees.run_branch(run_state)


def _run_worktree(args):
    ctx = context.build_context(project=args.project)
    setup_command = (ctx.config.commands or {}).get("setup") if ctx.config is not None else None
    result = worktrees.prepare_item_worktree(
        ctx.project_root,
        args.id,
        setup_command=setup_command,
        integration_branch=_sprint_branch_of_the_run(ctx, args.run),
    )
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
        return context.EXIT_OK
    print(f"worktree ready: {sanitize_for_terminal(result.worktree)}")
    print(
        f"  branch {sanitize_for_terminal(result.branch)} ({'created' if result.created else 'existing'}), "
        f"integration branch {sanitize_for_terminal(result.integration_branch)}, "
        f"{'rebased' if result.rebased else 'not rebased'}"
    )
    for commit in result.commits:
        print(f"  {commit['hash']} {sanitize_for_terminal(commit['subject'])}")
    if result.setup is None:
        print("  no commands.setup in ccpr.config.yml: nothing was run")
    else:
        print(f"  setup ok: {sanitize_for_terminal(result.setup['command'])}")
    return context.EXIT_OK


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


def _choose_sprint_run(ctx, explicit_run_id):
    """The run `ccpr sprint run` takes: `--run`, else the only open run that has a sprint.

    A session binding plays no role and none is written. Several such runs are a usage
    error. Without any, open runs are refused like a run without a sprint (exit 1); without
    an open run the refusal is the one of every run command.
    """
    if explicit_run_id:
        return explicit_run_id
    found = runs_mod.list_open(ctx.project_root)
    if not found.runs:
        if found.issues:
            raise runs_mod.RunFileError(context.unloadable_run_files_message(found.issues))
        raise context.NothingToDoError("no open run -- start one with `runs start <recipe>`")
    with_sprint = sorted(run_state.run for run_state in found.runs if run_state.sprint is not None)
    if len(with_sprint) == 1:
        return with_sprint[0]
    if with_sprint:
        raise context.UsageError(
            f"several open runs have a sprint ({', '.join(with_sprint)}) -- pass --run <id> to pick one"
        )
    message = (
        f"none of the open runs ({', '.join(sorted(run_state.run for run_state in found.runs))}) has a sprint "
        "for this iteration -- run `ccpr sprint start` first, or pass --run <id>"
    )
    if found.issues:
        message += f" | {context.unloadable_run_files_message(found.issues)}"
    raise sprintrun.RunnerRefusedError(message)


_CLAUDE_JSON_MAX_SIZE = 64 * 1024 * 1024


_TRUST_WAY_OUT = "start Claude Code once interactively in the project and accept the trust dialog"


def _claude_json_path():
    """`.claude.json` in `CLAUDE_CONFIG_DIR` when that is set and non-empty, else in the home directory."""
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(config_dir) if config_dir else Path.home()) / ".claude.json"


def _warn_when_project_is_untrusted(project_root):
    """Name an untrusted project before the first session; Claude Code's user config file (`.claude.json`) is only read.

    Claude Code ignores a project's allow rules until its trust dialog was accepted, which
    it records as `projects.<path>.hasTrustDialogAccepted`, keyed by the main checkout's root.
    The file may be a symlink; its target is read. A file that cannot be read or
    has another shape gives a notice, never a failure: the runner goes on either way.
    """
    path = _claude_json_path()
    missing = False
    try:
        projects = json.loads(saferead.read_text(os.path.realpath(path), _CLAUDE_JSON_MAX_SIZE)).get("projects")
    except (saferead.UnsafeFileReadError, ValueError, AttributeError) as exc:
        projects = None
        missing = getattr(exc, "missing", False)
    if not isinstance(projects, dict):
        message = f"could not check whether Claude Code trusts this project: {path}"
        context.print_notice("ccpr sprint run", f"{message}; {_TRUST_WAY_OUT}" if missing else message)
        return
    root = os.path.abspath(project_root)
    for key in (root, os.path.realpath(root)):
        entry = projects.get(key)
        if isinstance(entry, dict) and entry.get("hasTrustDialogAccepted") is True:
            return
    context.print_warning(
        "ccpr sprint run",
        f"Claude Code has not trusted {root}, so the sessions ignore the project's allow rules "
        f"(.claude/settings.json); {_TRUST_WAY_OUT}",
    )


def _ccpr_install_warning(own_ccpr, path_ccpr):
    """The warning text when the `ccpr` on PATH is not the runner's own install, else `None`."""
    way_out = "start `ccpr sprint run` from the install that is first on PATH"
    if path_ccpr is None:
        return (
            f"no ccpr on PATH (the runner's own is {own_ccpr}), but the session hooks run the `ccpr` on PATH; {way_out}"
        )
    if not own_ccpr.exists():
        return (
            f"no ccpr beside the interpreter ({own_ccpr}), and the session hooks run the `ccpr` on PATH "
            f"({path_ccpr}); {way_out}"
        )
    if os.path.realpath(own_ccpr) == os.path.realpath(path_ccpr):
        return None
    return (
        f"the runner's own ccpr ({own_ccpr}) is not the ccpr on PATH ({path_ccpr}), and the session hooks run "
        f"the `ccpr` on PATH; {way_out}"
    )


def _warn_when_ccpr_on_path_is_not_the_runners_install():
    message = _ccpr_install_warning(Path(sys.executable).parent / "ccpr", shutil.which("ccpr"))
    if message is not None:
        context.print_warning("ccpr sprint run", message)


def _run_run(args):
    if args.timeout <= 0:
        raise context.UsageError("--timeout must be positive")
    ctx = context.build_context(project=args.project)
    context.require_config(ctx)
    run_id = _choose_sprint_run(ctx, args.run)
    runs_mod.refuse_when_run_cannot_continue(ctx.resolution, ctx.project_root, run_id)
    claude_bin = sprintrun.find_claude()
    _warn_when_project_is_untrusted(ctx.project_root)
    _warn_when_ccpr_on_path_is_not_the_runners_install()
    with _terminate_like_ctrl_c():
        result = sprintrun.run_sprint(
            ctx.resolution,
            ctx.project_root,
            run_id,
            lambda: workitems.get_provider(ctx.project_root, ctx.config.work_items, project_key=_project_key(ctx)),
            claude_bin=claude_bin,
            timeout=args.timeout,
            test_command=(ctx.config.commands or {}).get("tests"),
        )
    _print_run_summary(result)
    sys.stdout.flush()
    if result.interrupted:
        return EXIT_INTERRUPTED
    return context.EXIT_OK if result.ok else context.EXIT_ENGINE_ERROR


SUBCOMMANDS = (
    context.Subcommand(
        "start",
        "start the sprint of the current iteration of a `repeat: per-sprint` phase",
        context.add_global_flags,
        _run_start,
    ),
    context.Subcommand("list", "list the project's sprints", context.add_global_flags, _run_list),
    context.Subcommand(
        "run",
        "human only: run the sprint's `unattended` step, one headless session per pickable item",
        _configure_run,
        _run_run,
    ),
    context.Subcommand(
        "worktree",
        "prepare the worktree of item <id> (create or rebase it) and run `commands.setup` in it",
        _configure_worktree,
        _run_worktree,
    ),
    context.Subcommand(
        "next-item",
        "the next pickable item of the sprint (ready, dependencies done); exit 3 and the reasons if none",
        context.add_global_flags,
        _run_next_item,
    ),
)
