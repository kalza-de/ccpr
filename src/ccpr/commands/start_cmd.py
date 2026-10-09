"""`ccpr start` -- replace this process with an interactive `claude` session
whose first message makes the orchestrator orient the human. Extra arguments
go to `claude` unchanged. A plain `claude` start is unaffected.
"""

import os
import shutil
import sys

from ..paths import detect_project_root
from . import context

START_PROMPT = "Orient me: report where this project stands and what you suggest next."

USAGE = (
    "usage: ccpr start [claude-args...]\n"
    "\n"
    "Open an interactive Claude Code session in the project root with a first\n"
    "message that makes the orchestrator report the project state. Extra\n"
    "arguments are passed to `claude` unchanged. Needs a terminal."
)


def _stdin_is_a_terminal():
    return sys.stdin is not None and sys.stdin.isatty()


def run(
    argv,
    ccpr_root,
    *,
    execvp=os.execvp,
    chdir=os.chdir,
    which=shutil.which,
    isatty=None,
):
    if isatty is None:
        isatty = _stdin_is_a_terminal

    if "--help" in argv or "-h" in argv:
        print(USAGE)
        return context.EXIT_OK

    if not isatty():
        context.print_error(
            "ccpr start", "needs an interactive terminal; not starting a nested session"
        )
        return context.EXIT_USAGE_ERROR

    if which("claude") is None:
        context.print_error("ccpr start", "`claude` not found on PATH")
        return context.EXIT_ENGINE_ERROR

    project_root = detect_project_root(ccpr_root)
    if project_root is None:
        context.print_error(
            "ccpr start",
            "could not determine the project root -- ccpr is not running from a .ccpr/ submodule layout",
        )
        return context.EXIT_USAGE_ERROR

    try:
        chdir(project_root)
        execvp("claude", ["claude", *argv, "--", START_PROMPT])
    except OSError as exc:
        context.print_error("ccpr start", exc)
        return context.EXIT_ENGINE_ERROR
    return context.EXIT_OK
