"""Argument parsing and dispatch for the `ccpr` command.

`check`, `init`, `config`, `start`, `hook` and the engine commands are dispatched manually
before argparse runs: each takes its own flags/trailing arguments that don't
fit the single optional "command" positional used for --version/--help.
"""

import argparse
import json
import sys
from pathlib import Path

from ccpr import __version__
from ccpr.commands import (
    cleanup_cmd,
    config_cmd,
    context,
    decide_cmd,
    gate_cmd,
    inbox_cmd,
    next_cmd,
    roadmap_cmd,
    runs_cmd,
    sprint_cmd,
    start_cmd,
    status_cmd,
    steps_cmd,
    workitem_cmd,
)
from ccpr.engine import gitops
from ccpr.engine.commandrun import shell_syntax_in_command
from ccpr.engine.gate import check_project_regulatory_packs, invalid_regulatory_packs
from ccpr.hooks import entrypoints as hook_entrypoints
from ccpr.hooks.context import CONSTITUTION_PATH, malformed_constitution_lines
from ccpr.install.run import run_init
from ccpr.paths import data_root
from ccpr.resolver import LOCAL_SOURCE_DIR, resolve_project
from ccpr.schema import document
from ccpr.schema.check import (
    CONFIG_FILENAME,
    check_file,
    discover_default_files,
    discover_work_item_files,
    load_work_items,
    milestones_file_path,
    sprints_file_path,
)
from ccpr.schema.config import ProjectConfig
from ccpr.schema.document import Issue

# Engine CLI subcommands (the "escape hatch"); see ccpr.commands.
ENGINE_COMMANDS = {
    "status": status_cmd.run,
    "next": next_cmd.run,
    "runs": runs_cmd.run,
    "step": steps_cmd.run_step,
    "outcome": steps_cmd.run_outcome,
    "gate": gate_cmd.run,
    "gate-manual": gate_cmd.run_manual,
    "decide": decide_cmd.run,
    "inbox": inbox_cmd.run,
    "item": workitem_cmd.run_item,
    "milestone": workitem_cmd.run_milestone,
    "roadmap": roadmap_cmd.run,
    "sprint": sprint_cmd.run,
    "cleanup": cleanup_cmd.run,
}


# Commands that never write project state, so they run while git is in the middle of
# an operation. Everything else (including every command added later) is refused
# there: a command is guarded unless it is listed here.
READ_ONLY_COMMANDS = {
    "check",  # validates files, prints a report
    "start",  # opens an interactive claude session, writes nothing itself
    "status",  # reads the run and prints it
    "next",  # reads the run and prints the next action
    "roadmap",  # reads the work-item store and prints it
}

# Command -> its read-only subcommands; `None` stands for "no subcommand" (the
# command's default view). A subcommand not listed is treated as writing.
READ_ONLY_SUBCOMMANDS = {
    "runs": {None, "select"},  # list open runs; `select` only binds the session (state under .git, no commit)
    # show the inbox; `mark-seen` only writes a marker under .git (no commit); ingest, note and resolve write
    "inbox": {None, "mark-seen"},
    "item": {"show", "list"},  # add and set write
    "milestone": {"list"},  # add and release write
    "sprint": {"list", "next-item"},  # start writes
    "config": {"detect", "show", "propose-mappings"},  # write writes ccpr.config.yml
}

_HELP_FLAGS = {"--help", "-h"}


def _is_read_only(argv):
    command, rest = argv[0], argv[1:]
    if command in READ_ONLY_COMMANDS or _HELP_FLAGS & set(rest):
        return True
    subcommand = rest[0] if rest and not rest[0].startswith("-") else None
    return subcommand in READ_ONLY_SUBCOMMANDS.get(command, set())


def _project_flag(argv):
    """The value argparse will use for `--project`: the last one given, in any
    unambiguous abbreviation (`--proj`, `--pro`), as `--x value` or `--x=value`.
    A value is taken from the next argument as argparse does, so a `--project`
    that is itself the value of another option is not told apart from the real
    one -- harmless, as argparse would then have rejected the line.
    """
    value = None
    for index, arg in enumerate(argv):
        name, equals, joined = arg.partition("=")
        if len(name) < 3 or not "--project".startswith(name):
            continue
        if equals:
            value = joined
        elif index + 1 < len(argv):
            value = argv[index + 1]
    return value


def _refuse_while_git_is_busy(argv):
    """Raise before a writing command does anything (no file write, no tracker
    call) if git is in the middle of an operation, its index is locked, or an
    item's, a run's or a sprint's branch (`item/*`, `run/*`, `sprint/*`) is checked out. A
    project root that cannot be determined is left to the command itself to
    report.
    """
    if argv[0] not in ENGINE_COMMANDS and argv[0] not in ("check", "init", "config", "start"):
        return
    if _is_read_only(argv):
        return
    try:
        project_root = gitops.project_root(_project_flag(argv[1:]))
    except gitops.ProjectRootError:
        return
    gitops.ensure_git_idle(project_root)
    gitops.ensure_not_on_item_branch(project_root)
    gitops.ensure_not_on_run_branch(project_root)
    gitops.ensure_not_on_sprint_branch(project_root)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="ccpr",
        description="ccpr process-framework command line interface.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"ccpr {__version__}",
    )
    # A plain positional, not add_subparsers(): argparse's "invalid choice"
    # error would print a "(choose from ...)" list that misleads for commands
    # dispatched manually.
    parser.add_argument(
        "command",
        nargs="?",
        metavar="<command>",
        help="ccpr subcommand: check, init, config, start, hook, " + ", ".join(ENGINE_COMMANDS),
    )
    return parser


def main(argv=None):
    """Run `ccpr <command>` and return its exit code. Engine commands report their own
    failures (`context.guarded`); this catches the rest (check, init, config, start,
    argument handling) with the same mapping, so no command ends in a traceback.
    """
    if argv is None:
        argv = sys.argv[1:]
    prog = f"ccpr {argv[0]}" if argv and not argv[0].startswith("-") else "ccpr"
    try:
        return _dispatch(argv)
    except Exception as exc:  # noqa: BLE001 -- no command may end in a bare traceback
        return context.failure_exit_code(prog, exc)


def _dispatch(argv):
    if argv:
        _refuse_while_git_is_busy(argv)
    if argv and argv[0] == "check":
        return _run_check(argv[1:])
    if argv and argv[0] == "init":
        return _run_init(argv[1:])
    if argv and argv[0] == "config":
        return config_cmd.run(argv[1:])
    if argv and argv[0] == "start":
        return start_cmd.run(argv[1:])
    if argv and argv[0] == "hook":
        return hook_entrypoints.run(argv[1:])
    if argv and argv[0] in ENGINE_COMMANDS:
        return ENGINE_COMMANDS[argv[0]](argv[1:])

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        return context.EXIT_OK

    print(
        f"ccpr: error: unknown command '{args.command}' -- run `ccpr --help` for the list of commands",
        file=sys.stderr,
    )
    return context.EXIT_USAGE_ERROR


def _run_check(argv):
    """Implements `ccpr check [PATH...]`.

    Exit codes: 0 = all valid, 1 = validation errors, 2 = usage error
    (a given path doesn't exist), 3 = nothing to check (zero files
    found is not a pass).
    """
    parser = argparse.ArgumentParser(prog="ccpr check")
    parser.add_argument(
        "paths",
        nargs="*",
        metavar="<path>",
        help=(
            "files or directories to check (default: the packaged recipes/, phases/ and agents/, "
            "the project's work-item files in `.ccpr-state/workitems/`, which the `files` provider "
            "writes (with their cross-checks), and the resolver check of "
            "the project's `.ccpr-custom` and the `recipe_sources` of ccpr.config.yml, "
            "whose files (only these) are not counted in `N file(s) checked`, and the project's own "
            "regulatory packs in `.ccpr-custom/regulatory/` and own agents in "
            "`.ccpr-custom/agents/`, whose files are not counted either). A ccpr.config.yml named as a path "
            "also gets a warning (not counted) for shell syntax in a `commands` entry, which runs without a shell"
        ),
    )
    args = parser.parse_args(argv)

    if args.paths:
        given = [Path(p) for p in args.paths]
        missing = [p for p in given if not p.exists()]
        if missing:
            for p in missing:
                print(f"ccpr check: error: no such file or directory: {p}", file=sys.stderr)
            return context.EXIT_USAGE_ERROR

        # Keyed by the resolved directory plus the file name, not the resolved
        # file: dedupes a file reachable via two arguments while preserving
        # first-seen order, and keeps a symlink apart from the file it points to.
        collected = {}
        for p in given:
            for f in sorted(p.rglob("*.md")) if p.is_dir() else [p]:
                collected[f.parent.resolve() / f.name] = f
        files = list(collected.values())
        work_item_files = []
    else:
        # Without a project root there is no project to check: fail, never succeed.
        work_item_project_root = gitops.project_root()
        for number in malformed_constitution_lines(work_item_project_root):
            context.print_warning(
                "ccpr check",
                f"{CONSTITUTION_PATH}:{number}: not a rule of the form `- C<n>: <sentence>` -- skipped",
            )
        files = discover_default_files(data_root())
        work_item_files = discover_work_item_files(work_item_project_root)
        for store_file in (milestones_file_path(work_item_project_root), sprints_file_path(work_item_project_root)):
            if store_file.is_file():
                work_item_files = [*work_item_files, store_file]
        files = [*files, *work_item_files]

    if not files:
        print("ccpr check: 0 file(s) checked -- nothing to check", file=sys.stderr)
        return context.EXIT_NOTHING_TO_DO

    error_count = 0
    # The resolver re-validates ccpr's own files, so an issue can reappear in
    # resolution.errors; dedupe on (file, field, reason, line), errors and
    # warnings each in their own set.
    printed_errors = set()
    printed_warnings = set()

    def _first_sighting(issue, printed):
        key = (issue.file, issue.field, issue.reason, issue.line)
        if key in printed:
            return False
        printed.add(key)
        return True

    def _print_issue(issue):
        nonlocal error_count
        if _first_sighting(issue, printed_errors):
            print(issue.format())
            error_count += 1

    def _print_warning(issue):
        if _first_sighting(issue, printed_warnings):
            context.print_warning("ccpr check", issue.format())

    for path in files:
        file_issues = check_file(path)
        for issue in file_issues:
            _print_issue(issue)
        if args.paths and not file_issues and path.name == CONFIG_FILENAME:
            for issue in _regulatory_name_issues(path):
                _print_issue(issue)
            for issue in _command_shell_syntax_warnings(path):
                _print_warning(issue)

    if not args.paths:
        # load_work_items() re-parses the files to add cross-file issues a
        # single file's schema can't see (dangling parent/milestone, non-epic
        # parent, duplicate milestone or id after a bad merge); the dedup
        # above collapses the re-parsed structural issues.
        for issue in load_work_items(work_item_project_root).issues:
            _print_issue(issue)

        for issue in check_project_regulatory_packs(data_root(), work_item_project_root):
            _print_issue(issue)

        resolver_errors, resolver_warnings = _resolver_issues(work_item_project_root)
        for issue in resolver_errors:
            _print_issue(issue)
        for issue in resolver_warnings:
            _print_warning(issue)

    print(f"{len(files)} file(s) checked, {error_count} error(s)")
    return context.EXIT_ENGINE_ERROR if error_count else context.EXIT_OK


def _run_init(argv):
    """Implements `ccpr init`: parses flags and renders the result of
    `ccpr.install.run.run_init` (technical setup only). Exit codes: 0 ok, 1 a
    setup step or the self-test failed, 2 usage error (no project root).
    """
    parser = argparse.ArgumentParser(prog="ccpr init")
    parser.add_argument(
        "--project",
        metavar="<dir>",
        help="start directory of the project root lookup (default: CLAUDE_PROJECT_DIR, else the working directory)",
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="never prompt; fail instead of offering to run `git init`",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print a machine-readable JSON summary instead of plain text",
    )
    args = parser.parse_args(argv)

    outcome = run_init(data_root=data_root(), project=args.project, non_interactive=args.non_interactive)

    if args.json:
        print(json.dumps(outcome.as_json_dict(), indent=2))
    else:
        for message in outcome.messages:
            print(message)
        for error in outcome.errors:
            print(f"ccpr init: error: {error}", file=sys.stderr)

    return outcome.exit_code


def _regulatory_name_issues(config_path):
    """An `Issue` per `regulatory` name of the named config that the gate could not resolve; the project packs
    are those of the directory the config lies in, not of the working directory's project.
    """
    config = document.load_yaml_document(config_path, ProjectConfig).document
    custom_root = config_path.absolute().parent / LOCAL_SOURCE_DIR
    return [
        Issue(str(config_path), "regulatory", reason)
        for _, reason in invalid_regulatory_packs(data_root(), config.regulatory, custom_root)
    ]


def _command_shell_syntax_warnings(config_path):
    """An `Issue` per `commands` entry of the named config that uses shell syntax, which a command line
    run without a shell does not support.
    """
    config = document.load_yaml_document(config_path, ProjectConfig).document
    issues = []
    for name, command_line in (config.commands or {}).items():
        construct = shell_syntax_in_command(command_line)
        if construct:
            reason = (
                f"runs without a shell, so {construct} does not work -- "
                "wrap it in sh -c '...', or move it into a Makefile target or a script"
            )
            issues.append(Issue(str(config_path), f"commands.{name}", reason))
    return issues


def _resolver_issues(project_root):
    _, resolution = resolve_project(data_root(), project_root)
    return resolution.errors, resolution.warnings
