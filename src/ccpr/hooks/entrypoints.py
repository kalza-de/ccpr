"""`ccpr hook <name>`: the Claude Code hooks ccpr ships, run from the installed
package.

Each entry point wires one hook's logic to its harness and hands the harness the
process exit code. `data_root()` is called inside the function given to the
harness, so a failure there blocks a guard (exit 2) and never blocks a context
hook (`ccpr.hooks.harness`, `ccpr.hooks.context_harness`).

The command's own usage errors (unknown name, bad arguments) exit 1, never 2: a
guard's registered shell command turns every code but its own 2 into the
fail-closed message, and a context hook must not block.
"""

import argparse
import os

from ccpr.hooknames import HOOK_KINDS
from ccpr.hooks.context import build_prompt_status_line, build_session_start_context, build_subagent_start_context
from ccpr.hooks.context_harness import run_context_hook
from ccpr.hooks.harness import run_guard
from ccpr.hooks.team import decide as team_decide
from ccpr.paths import data_root

EXIT_USAGE_ERROR = 1


def _team_guard(ccpr_root):
    def decide(payload):
        return team_decide(payload, data_root=data_root(), env=os.environ)

    return run_guard(
        decide,
        name="team_guard",
        required_fields={"tool_name": str, "session_id": str},
    )


def _session_start(ccpr_root):
    def build(payload):
        return build_session_start_context(payload, ccpr_root=ccpr_root, data_root=data_root(), env=os.environ)

    return run_context_hook(build, name="session_start", required_fields={"session_id": str})


def _prompt_status(ccpr_root):
    def build(payload):
        return build_prompt_status_line(payload, data_root=data_root(), env=os.environ)

    return run_context_hook(build, name="prompt_status", required_fields={"session_id": str})


def _subagent_start(ccpr_root):
    def build(payload):
        return build_subagent_start_context(payload, data_root=data_root(), env=os.environ)

    return run_context_hook(
        build,
        name="subagent_start",
        required_fields={"session_id": str},
        degrade_to_stderr=True,
    )


ENTRY_POINTS = {
    "team-guard": _team_guard,
    "session-start": _session_start,
    "prompt-status": _prompt_status,
    "subagent-start": _subagent_start,
}


class _HookArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # One line, no usage block: of a failing hook's stderr Claude Code shows
        # only the first line.
        self.exit(EXIT_USAGE_ERROR, f"{self.prog}: error: {message}\n")


def _parse(argv):
    parser = _HookArgumentParser(prog="ccpr hook", description="Run one of ccpr's Claude Code hooks.")
    parser.add_argument("name", metavar="<name>", choices=sorted(HOOK_KINDS), help="the hook: " + ", ".join(sorted(HOOK_KINDS)))
    return parser.parse_args(argv)


def run(argv, ccpr_root):
    """Run the hook named in `argv` and return its exit code. `ccpr_root` is the
    ccpr checkout the drift line of `session-start` is computed against.
    """
    try:
        args = _parse(argv)
    except SystemExit as exit_request:  # usage error (1) or --help (0)
        return exit_request.code
    return ENTRY_POINTS[args.name](ccpr_root)
