"""Finding the sessions of a run that has no record of them (`bindings.recorded_sessions`), for
`ccpr runs measure`: a main transcript of this project counts as a session of the run when one of its Bash
tool calls is a `ccpr` call (also behind `NAME=value` words or `caffeinate` with its flags) that changes the run
and names it, a `ccpr runs start` whose result names it, or a
`ccpr` call that changes the run and names none whose result carries `"run": "<id>"` as a top-level field of
its pretty-printed `--json` output (a session that went on with the run without `--run`). A call that names
another run never matches through its result.

Not matched: a call that only reads (`status`, `item show`, `cat` of the run file, `git log --grep`), the
run id in text, in another tool or anywhere else in a result, and a session that went on with the run
without naming it and without `--json`. The scan is lenient on purpose: a line or file it cannot read is
skipped, since it only decides which transcripts are looked at; the strict read follows in `transcripts`.
"""

import json
import os
import re
import shlex
from pathlib import Path

from .. import saferead
from . import gitops
from .transcripts import MAX_TRANSCRIPT_BYTES, projects_dir

_SEGMENT_SEPARATORS = re.compile(r"&&|;|\||\n")
_CHANGING_COMMANDS = {"step", "outcome", "gate", "gate-manual", "decide", "sprint"}
_CHANGING_RUNS_COMMANDS = {"select", "take-over", "abandon", "land", "bind"}
_RUNS_COMMANDS_WITH_RUN_ARGUMENT = {"select", "take-over", "abandon"}
_ENV_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
_CAFFEINATE_FLAG = re.compile(r"-[A-Za-z]+")
_CAFFEINATE_FLAGS_WITH_ARGUMENT = {"-t", "-w"}
_STARTED_LINE = re.compile(r"^started (\S+)", re.MULTILINE)
_NO_RUN = None
_NOT_A_CHANGING_CALL = ""
_RUN_FIELD = re.compile(r'"run":\s*"([^"]+)"')
_TOP_LEVEL_RUN_LINE = re.compile(r'^  "run": "([^"]+)",?$', re.MULTILINE)  # of pretty-printed `--json` output


def sessions_naming_run(project_root, run_id):
    """The main transcript files of this project (its main checkout and the worktrees under it) that name the run."""
    files = [path for directory in _project_directories(project_root) for path in sorted(directory.glob("*.jsonl"))]
    return sorted((path for path in files if _names_run(path, run_id)), key=lambda path: path.name)


def _encode(path):
    """How Claude Code turns a working directory into a directory name: every character that is not a
    letter or a digit becomes `-`."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def _project_directories(project_root):
    root = projects_dir()
    main_checkouts = {gitops.common_dir(project_root).parent, Path(os.path.abspath(project_root))}
    directories = []
    for encoded in sorted({_encode(path) for path in main_checkouts}):
        directories.append(root / encoded)
        directories.extend(sorted(root.glob(f"{encoded}--ccpr-worktrees-*")))
    return [directory for directory in directories if directory.is_dir()]


def _names_run(path, run_id):
    try:
        text = saferead.read_text(path, MAX_TRANSCRIPT_BYTES)
    except saferead.UnsafeFileReadError:
        return False
    start_calls = set()  # tool_use ids of `ccpr runs start` calls
    unnamed_calls = set()  # tool_use ids of run-changing `ccpr` calls that name no run
    for line in text.split("\n"):  # not splitlines(): it also splits a JSON string at U+0085, U+2028, U+2029
        if run_id not in line and "ccpr" not in line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or not isinstance(entry.get("message"), dict):
            continue
        content = entry["message"].get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and block.get("name") == "Bash":
                tool_input = block.get("input")
                command = tool_input.get("command") if isinstance(tool_input, dict) else None
                if isinstance(command, str) and _command_names_run(
                    command, run_id, start_calls, unnamed_calls, block.get("id")
                ):
                    return True
            elif block.get("type") == "tool_result":
                tool_id = block.get("tool_use_id")
                if tool_id in start_calls and _start_result_names_run(block.get("content"), run_id):
                    return True
                if tool_id in unnamed_calls and _result_names_run_field(block.get("content"), run_id):
                    return True
    return False


def _command_names_run(command, run_id, start_calls, unnamed_calls, tool_id):
    for segment in _SEGMENT_SEPARATORS.split(command):
        try:
            words = shlex.split(segment)
        except ValueError:
            words = segment.split()
        words = _without_wrapper(words)
        if words[:2] == ["ccpr", "runs"] and words[2:3] == ["start"]:
            start_calls.add(tool_id)
        names = _run_named_by_changing_call(words)
        if names == run_id:
            return True
        if names == _NO_RUN:
            unnamed_calls.add(tool_id)
    return False


def _without_wrapper(words):
    """`words` without what may stand before `ccpr`: `NAME=value` words, then `caffeinate` with its flags. Any
    other wrapper (`env`, `nice`, `time`, `--`) is left in place, and the call behind it is not recognised."""
    start = 0
    while start < len(words) and _ENV_ASSIGNMENT.match(words[start]):
        start += 1
    if words[start : start + 1] != ["caffeinate"]:
        return words[start:]
    start += 1
    while start < len(words) and _CAFFEINATE_FLAG.fullmatch(words[start]):
        start += 2 if words[start] in _CAFFEINATE_FLAGS_WITH_ARGUMENT else 1
    return words[start:]


def _run_named_by_changing_call(words):
    """The run a run-changing `ccpr` call names (`--run`, or the run argument of `runs select`, `take-over` and
    `abandon`); `_NO_RUN` when it names none; `_NOT_A_CHANGING_CALL` for any other command."""
    if len(words) < 2 or words[0] != "ccpr":
        return _NOT_A_CHANGING_CALL
    changes = words[1] in _CHANGING_COMMANDS
    argument = None
    if words[1] == "runs" and len(words) > 2 and words[2] in _CHANGING_RUNS_COMMANDS:
        changes = True
        if words[2] in _RUNS_COMMANDS_WITH_RUN_ARGUMENT and words[3:4] and not words[3].startswith("-"):
            argument = words[3]
    if not changes:
        return _NOT_A_CHANGING_CALL
    for word, following in zip(words, [*words[1:], None]):
        if word.startswith("--run="):
            return word[len("--run=") :]
        if word == "--run":
            return following or _NOT_A_CHANGING_CALL
    return argument


def _result_text(content):
    if isinstance(content, list):
        texts = (block.get("text") for block in content if isinstance(block, dict))
        content = "\n".join(text for text in texts if isinstance(text, str))
    return content if isinstance(content, str) else ""


def _start_result_names_run(content, run_id):
    text = _result_text(content)
    started = _STARTED_LINE.findall(text) + _RUN_FIELD.findall(text)
    return run_id in started


def _result_names_run_field(content, run_id):
    """Whether the result carries `"run": "<run_id>"` as a top-level field of pretty-printed JSON, which is what
    the `--json` output of a call on a run starts with; a run id elsewhere in the result is not enough."""
    return run_id in _TOP_LEVEL_RUN_LINE.findall(_result_text(content))
