"""Finding the sessions of a run that has no record of them (`bindings.recorded_sessions`), for
`ccpr runs measure`: a main transcript of this project counts as a session of the run when one of its Bash
tool calls is a `ccpr` call that changes the run and names it, or a `ccpr runs start` whose result names it.

Not matched: a call that only reads (`status`, `item show`, `cat` of the run file, `git log --grep`), the
run id in text or in another tool, and a session that went on with the run only through the automatic
binding without ever naming it. The scan is lenient on purpose: a line or file it cannot read is skipped,
since it only decides which transcripts are looked at; the strict read follows in `transcripts`.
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
_STARTED_LINE = re.compile(r"^started (\S+)", re.MULTILINE)
_RUN_FIELD = re.compile(r'"run":\s*"([^"]+)"')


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
    for line in text.splitlines():
        if run_id not in line and "runs start" not in line:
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
                command = (block.get("input") or {}).get("command")
                if isinstance(command, str) and _command_names_run(command, run_id, start_calls, block.get("id")):
                    return True
            elif block.get("type") == "tool_result" and block.get("tool_use_id") in start_calls:
                if _start_result_names_run(block.get("content"), run_id):
                    return True
    return False


def _command_names_run(command, run_id, start_calls, tool_id):
    for segment in _SEGMENT_SEPARATORS.split(command):
        try:
            words = shlex.split(segment)
        except ValueError:
            words = segment.split()
        if words[:2] == ["ccpr", "runs"] and words[2:3] == ["start"]:
            start_calls.add(tool_id)
        elif _changes_run_and_names_it(words, run_id):
            return True
    return False


def _changes_run_and_names_it(words, run_id):
    if len(words) < 2 or words[0] != "ccpr":
        return False
    changes = words[1] in _CHANGING_COMMANDS
    if words[1] == "runs" and len(words) > 2 and words[2] in _CHANGING_RUNS_COMMANDS:
        changes = True
        if words[2] in _RUNS_COMMANDS_WITH_RUN_ARGUMENT and words[3:4] == [run_id]:
            return True
    if not changes:
        return False
    return any(
        word == f"--run={run_id}" or (word == "--run" and following == run_id)
        for word, following in zip(words, [*words[1:], None])
    )


def _start_result_names_run(content, run_id):
    if isinstance(content, list):
        content = "\n".join(block.get("text", "") for block in content if isinstance(block, dict))
    if not isinstance(content, str):
        return False
    started = _STARTED_LINE.findall(content) + _RUN_FIELD.findall(content)
    return run_id in started
