"""Shared context resolution for every engine CLI command: project root,
session, run selection, and the loaded config/resolution. Separate from
`ccpr.cli` because engine commands additionally need run selection.
"""

import argparse
import functools
import os
import sys
import traceback
from dataclasses import dataclass
from pathlib import Path

from .. import versioning
from ..engine import gitops, integrity
from ..engine import runs as runs_mod
from ..engine import session as session_mod
from ..engine.workitems import WorkItemError
from ..errors import EngineError
from ..paths import data_root as packaged_data_root
from ..legacy_layout import refuse_legacy_local_dir
from ..resolver import resolve_project
from ..sessionid import UnsafeSessionId
from ..text_safety import sanitize_for_terminal

EXIT_OK = 0
EXIT_ENGINE_ERROR = 1
EXIT_USAGE_ERROR = 2
EXIT_NOTHING_TO_DO = 3
# The command refused because the installed ccpr cannot serve it (older than the
# project's or the run's version, or without the run's recipe or phase); a human
# acts first, e.g. installs a newer ccpr or pins the version.
EXIT_NEEDS_CONFIRMATION = 4


@dataclass(frozen=True)
class Subcommand:
    """One subcommand of a command group: its name, the one-line `help`, how to
    `configure` its argparse parser and what to `run` with the parsed arguments.
    """

    name: str
    help: str
    configure: object
    run: object


def build_group_parser(prog, description, subcommands, default=None):
    """The parser of a command group, built from its table of `subcommands`, so
    `--help` lists what is really dispatched. `default` (a `Subcommand` with no
    name) is what runs when no subcommand is given; without it one is required.
    """
    parser = argparse.ArgumentParser(prog=prog, description=description)
    if default is not None:
        default.configure(parser)
        parser.set_defaults(handler=default.run)
    group = parser.add_subparsers(dest="subcommand", required=default is None)
    for subcommand in subcommands:
        sub = group.add_parser(subcommand.name, help=subcommand.help, description=subcommand.help)
        subcommand.configure(sub)
        sub.set_defaults(handler=subcommand.run)
    return parser


def run_group(parser, argv):
    """Parse `argv` with a group parser and run the chosen handler.

    A subcommand must be the first argument: the hooks look for `ccpr runs abandon`
    as written, so `ccpr runs --json abandon` must not reach `abandon`. argparse
    matches subcommand names exactly (no abbreviations), which the hooks rely on too.
    """
    args = parser.parse_args(argv)
    if args.subcommand is not None and argv[0] != args.subcommand:
        parser.error(f"'{args.subcommand}' must be the first argument")
    return args.handler(args)


class UsageError(Exception):
    """A CLI usage problem -- maps to exit code 2."""


class InvalidConfigError(EngineError):
    """`ccpr.config.yml` exists but is invalid. Engine commands refuse to run on
    it: with the config ignored they would run recipes and gates (dropping e.g.
    regulatory criteria) as if the project had never configured them. `ccpr.cli`
    turns it into the engine-error exit code.
    """


class NothingToDoError(Exception):
    """Nothing to do right now (e.g. no open run) -- maps to exit code 3."""


@dataclass
class Context:
    """Everything a command needs once its global flags are parsed."""

    project_root: Path
    config: object  # ProjectConfig | None
    resolution: object  # ccpr.resolver.Resolution
    session_id: str | None


def _safe_session_id(env):
    session_id = env.get("CCPR_SESSION_ID")
    if not session_id:
        return None
    return session_id


def build_context(*, project=None, env=None, data_root=None):
    """Resolve the project root, load its config, and resolve every
    recipe/phase across all sources. `data_root` is where ccpr's own
    agents/recipes/phases are read from; default: the packaged data.

    The project root is `gitops.project_root()`: the main checkout of the git
    repository containing `project` (else `CLAUDE_PROJECT_DIR`, else the working
    directory). Raises `gitops.ProjectRootError` (exit 2) when there is none, and
    `InvalidConfigError` if a config file exists but is invalid (a missing
    config is fine).
    """
    env = os.environ if env is None else env
    project_root = gitops.project_root(project, env=env)
    refuse_legacy_local_dir(project_root)

    config_load, resolution = resolve_project(data_root or packaged_data_root(), project_root)
    if config_load.error:
        raise InvalidConfigError(config_load.error)
    config = config_load.config

    return Context(
        project_root=project_root,
        config=config,
        resolution=resolution,
        session_id=_safe_session_id(env),
    )


def require_config(ctx):
    """Refuse, as a usage error naming the project root, when the project has no
    `ccpr.config.yml` (commands that need `work_items.provider`).
    """
    if ctx.config is None:
        raise UsageError(f"no ccpr.config.yml found in {ctx.project_root} -- work_items.provider is not configured")


def resolve_run_id(ctx, explicit_run_id):
    """The run id `resolve_run()` selects; see it for the rules."""
    return resolve_run(ctx, explicit_run_id)[0]


def resolve_run(ctx, explicit_run_id):
    """`(run_id, source)` for the run an engine command should act on, `source` being
    how it was selected: "flag", "session" or "sole-open". `--run` wins; else the open run
    bound to the current session (`CCPR_SESSION_ID`); else the one open run.
    Raises `UsageError` if several runs are open, `RunFileError` (exit 1) if none is
    open and a run file does not load, `NothingToDoError` if none is open and there
    is no such file. A valid open run is used although another run file does not load.

    A binding to a closed run reads as unbound. A binding to a missing run file
    (closed elsewhere, or hidden by a branch switch) is ignored but kept, and
    selecting the one open run then does not rebind the session. Otherwise
    selecting the one open run binds the session to it, so hooks and CLI agree
    afterwards; `--run` never changes a binding.
    """
    if explicit_run_id:
        return explicit_run_id, "flag"

    bindable = bool(ctx.session_id)
    if ctx.session_id:
        try:
            bound_id, bound = session_mod.bound_run_state(ctx.project_root, ctx.session_id)
        except UnsafeSessionId:
            # A malformed CCPR_SESSION_ID is an environment problem; fall
            # through to the open-runs check, without binding.
            bound_id, bound, bindable = None, None, False
        if bound is not None and bound.status == "open":
            return bound.run, "session"
        if bound_id is not None and bound is None:
            bindable = False  # keep a binding to a missing run file: the file may come back

    result = runs_mod.list_open(ctx.project_root)
    open_runs = result.runs

    if len(open_runs) == 1:
        run_id = open_runs[0].run
        if bindable:
            _bind_session(ctx, run_id)
        return run_id, "sole-open"
    if not open_runs:
        if result.issues:
            raise runs_mod.RunFileError(unloadable_run_files_message(result.issues))
        raise NothingToDoError("no open run -- start one with `runs start <recipe>`")

    ids = ", ".join(sorted(r.run for r in open_runs))
    raise UsageError(f"multiple open runs ({ids}) -- pass --run <id> to disambiguate")


def unloadable_run_files_message(issues):
    """One line naming each run file that does not load, with its load errors and,
    worded like the error for a bound run, how to give that run up.
    """
    by_file = {}
    for issue in issues:
        by_file.setdefault(issue.file, []).append(issue.format())
    parts = []
    for file, details in by_file.items():
        hint = integrity.abandon_hint(file) if file.endswith(".md") else ""
        parts.append(f"run file {file} is invalid: {'; '.join(details)}{hint}")
    return " | ".join(parts)


def resolve_run_id_for_change(ctx, explicit_run_id):
    """`resolve_run_id()` for a command that writes the run or acts on its behalf: it
    refuses (`CcprMismatchError`, exit 4) a run the installed ccpr cannot continue
    (see `runs.refuse_when_run_cannot_continue()`). Call it first, before anything is
    written, committed or created. Once the run is accepted, the session of the
    environment is recorded as having served it, whether the run came from `--run`, the
    binding or the automatic selection; `resolve_run_id()` and `resolve_run()` never record.
    """
    run_id = resolve_run_id(ctx, explicit_run_id)
    runs_mod.refuse_when_run_cannot_continue(ctx.resolution, ctx.project_root, run_id)
    session_mod.record_session(ctx.project_root, ctx.session_id, run_id)
    return run_id


def check_installed_version_against_pin(ctx, prog):
    """For a command that starts a run: refuse (`CcprMismatchError`, exit 4) when the
    installed ccpr is older than the project's `ccpr_version`, warn on stderr when it is
    newer. A project without a pin passes silently.
    """
    expected = ctx.config.ccpr_version if ctx.config is not None else None
    if expected is None:
        return
    installed = versioning.installed_version()
    verdict = versioning.classify(installed, expected)
    if verdict == versioning.OLDER:
        raise runs_mod.CcprMismatchError(versioning.older_refusal(expected, installed))
    if verdict == versioning.NEWER:
        print_warning(prog, versioning.newer_warning(expected, installed))


def _bind_session(ctx, run_id):
    # The binding is a convenience: a command that only reads must not fail on it.
    try:
        session_mod.bind(ctx.project_root, ctx.session_id, run_id)
    except (OSError, EngineError, UnsafeSessionId) as exc:
        print_warning("ccpr", f"could not bind this session to {run_id}: {exc}")


def add_global_flags(parser):
    """`--project`, `--run`, `--json` -- shared by every engine command."""
    parser.add_argument(
        "--project",
        metavar="<dir>",
        help="start directory of the project root lookup (default: CLAUDE_PROJECT_DIR, else the working directory)",
    )
    parser.add_argument("--run", metavar="<run-id>", help="run id to act on (default: auto-selected)")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON instead of plain text")
    return parser


# -- shared, sanitizing stderr printers -----------------------------------
#
# An exception from a work-item provider can embed tracker-controlled text,
# so every command prints errors/warnings through these: the printer, not
# the raise site, is the trust boundary.


def print_error(prog, exc):
    """Print `"{prog}: error: {message}"` to stderr, `str(exc)` run through
    `sanitize_for_terminal()`.
    """
    print(f"{prog}: error: {sanitize_for_terminal(str(exc))}", file=sys.stderr)


def print_notice(prog, exc):
    """Print `"{prog}: {message}"` to stderr (no "error:" word), for exceptions
    whose message reads as a complete sentence, e.g. `NothingToDoError`.
    Sanitized like `print_error()`.
    """
    print(f"{prog}: {sanitize_for_terminal(str(exc))}", file=sys.stderr)


def failure_exit_code(prog, exc):
    """Report a failed command and return its exit code: usage error or no project root 2, nothing to
    do 3, a ccpr that cannot serve the command 4, any other `EngineError` 1. Anything
    else is an unexpected exception: it is reported as an engine error naming its
    type, never as a bare traceback (`CCPR_DEBUG=1` adds the traceback). The one mapping from failure to code;
    commands catch a specific error only where they need a different code.
    """
    if isinstance(exc, NothingToDoError):
        print_notice(prog, exc)
        return EXIT_NOTHING_TO_DO
    if isinstance(exc, (UsageError, gitops.ProjectRootError)):
        print_error(prog, exc)
        return EXIT_USAGE_ERROR
    if isinstance(exc, runs_mod.CcprMismatchError):
        print_error(prog, exc)
        return EXIT_NEEDS_CONFIRMATION
    if isinstance(exc, EngineError):
        print_error(prog, exc)
        return EXIT_ENGINE_ERROR
    print_error(prog, f"unexpected {type(exc).__name__}: {exc}")
    if os.environ.get("CCPR_DEBUG") == "1":
        traceback.print_exception(exc)
    return EXIT_ENGINE_ERROR


def guarded(prog):
    """Decorator for a command's entry point: failures become messages and exit
    codes through `failure_exit_code()`.
    """

    def decorate(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001 -- no command may end in a bare traceback
                return failure_exit_code(prog, exc)

        return wrapper

    return decorate


def print_login_hint(prog, provider):
    """Print the provider's hint on how to make the acting login known, if it has one."""
    try:
        hint = provider.missing_login_hint()
    except WorkItemError as exc:
        print_warning(prog, exc)
        return
    if hint is not None:
        print_notice(prog, hint)


def print_warning(prog, message):
    """Print `"{prog}: warning: {message}"` to stderr, sanitized like
    `print_error()`.
    """
    print(f"{prog}: warning: {sanitize_for_terminal(str(message))}", file=sys.stderr)
