"""Running a configured command line (`commands.<name>` of `ccpr.config.yml`):
parsed with `shlex.split`, run without a shell. Shared by the gate's command
criteria and the worktree setup, so both parse and time out the same way.
"""

import shlex
import subprocess
from dataclasses import dataclass

from ..errors import EngineError

OUTPUT_TAIL_CHARS = 4000
DEFAULT_COMMAND_TIMEOUT_SECONDS = 30 * 60


class CommandNotRunError(EngineError):
    """The command line could not be run at all: unparsable, empty, not startable or timed out."""


@dataclass(frozen=True)
class CommandOutcome:
    returncode: int
    output_tail: str  # the end of stdout followed by stderr
    output: str  # all of stdout followed by stderr


def run_command_line(command_str, cwd, timeout):
    """Run `command_str` in `cwd` and return its `CommandOutcome`; any exit status is an outcome.

    Raises `CommandNotRunError` (message: why) when there is no exit status to report.
    """
    try:
        argv = shlex.split(command_str)
    except ValueError as exc:
        raise CommandNotRunError(f"could not parse: {exc}") from exc
    if not argv:
        raise CommandNotRunError("empty command")
    try:
        result = subprocess.run(argv, cwd=str(cwd), capture_output=True, timeout=timeout, shell=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise CommandNotRunError(str(exc)) from exc
    output = _decode(result.stdout) + _decode(result.stderr)
    return CommandOutcome(result.returncode, output[-OUTPUT_TAIL_CHARS:], output)


def _decode(data):
    return data.decode("utf-8", errors="backslashreplace")
