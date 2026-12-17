"""Running a configured command line (`commands.<name>` of `ccpr.config.yml`):
parsed with `shlex.split`, run without a shell. Shared by the gate's command
criteria and the worktree setup, so both parse and time out the same way.
"""

import re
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


_VAR_ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
_OPERATOR_WORD = re.compile(r"&&|\|\||\||;")
_REDIRECT_WORD = re.compile(r"\d*[<>]")


def shell_syntax_in_command(command_line):
    """Name the first shell construct in `command_line`, which runs without a shell and so would not work,
    or return None. The names: "a leading cd", "a VAR=value prefix", "a shell operator", "a redirect".

    Quoted text and backslash-escaped characters never count. A line `shlex.split` cannot parse gives None:
    `run_command_line` reports that one.
    """
    try:
        shlex.split(command_line)
    except ValueError:
        return None
    words = _mask_quoted(command_line).split()
    if not words:
        return None
    if words[0] == "cd":
        return "a leading cd"
    if _VAR_ASSIGNMENT.match(words[0]):
        return "a VAR=value prefix"
    if any(_OPERATOR_WORD.search(word) or word == "&" for word in words):
        return "a shell operator"
    if any(_REDIRECT_WORD.match(word) for word in words):
        return "a redirect"
    return None


def _mask_quoted(text):
    """`text` with each quoted or backslash-escaped character, and the quote characters, replaced by `_`
    (POSIX shlex rules: a backslash is literal inside single quotes and escapes only `"` and `\\` inside double ones).
    """
    masked = []
    quote = None
    escaped = False
    for char in text:
        if escaped:
            escaped = False
            masked.append("_")
        elif quote == "'":
            if char == "'":
                quote = None
            masked.append("_")
        elif char == "\\":
            escaped = True
            masked.append("_")
        elif quote == '"':
            if char == '"':
                quote = None
            masked.append("_")
        elif char in "'\"":
            quote = char
            masked.append("_")
        else:
            masked.append(char)
    return "".join(masked)


def _decode(data):
    return data.decode("utf-8", errors="backslashreplace")
