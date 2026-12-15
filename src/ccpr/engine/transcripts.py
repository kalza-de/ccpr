"""Claude Code session transcripts, read for `ccpr runs measure`.

The transcript format is Claude Code's own and undocumented, so this module is strict about what it
counts and lenient about the rest: every `assistant` line is a counted entry and must carry the fields
below, else the read fails naming the file, the line and the Claude Code version (never the content);
entries of any other type are not counted and are only looked at for their time and for whether a human
wrote them. A `user` entry without an `origin` that is flagged `isMeta` or `isCompactSummary` is Claude
Code's own bookkeeping before a human's entry and is no event at all. A line that is not a JSON object
fails too, except the last line of a file that has no line ending and does not parse: it is still being
written.

Counted per message id, not per line: one assistant message is often written as several lines that
repeat its usage, so per field the largest value counts, and a tool call counts once per `tool_use` id,
across all files (a forked or resumed session may hold a copy of earlier history).

A transcript is read only. Files are opened through `ccpr.saferead` (no symlink, regular files only).
"""

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from .. import saferead
from ..errors import EngineError
from ..sessionid import sanitize_session_id

MAX_TRANSCRIPT_BYTES = 512 * 1024 * 1024
_MAX_META_BYTES = 1024 * 1024
_UNKNOWN = "unknown"
_UNKNOWN_AGENT = "unknown agent"
_EPOCH = datetime.fromisoformat("1970-01-01T00:00:00+00:00")
_MILLISECOND = timedelta(milliseconds=1)
_USAGE_FIELDS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
_HUMAN_COMMAND_PREFIXES = ("<bash-input>", "<command-name>")


class MeasureError(EngineError):
    """A measurement cannot be made or trusted: an unreadable transcript, an entry that cannot be counted, a
    run that is not measurable."""


@dataclass(frozen=True)
class Source:
    """One transcript file: a session's main file, or the file of one subagent start (`agent` is its type)."""

    path: Path
    kind: str  # "main" or "subagent"
    agent: str | None


@dataclass(frozen=True)
class Event:
    ts_ms: int
    human: bool  # this entry is something a human wrote or answered
    source: int  # index into the sources that were read


@dataclass
class Message:
    id: str
    ts_ms: int
    usage: dict
    tool_ids: set = field(default_factory=set)
    source: int = 0


@dataclass
class Transcripts:
    events: list = field(default_factory=list)  # Event, in file order
    messages: dict = field(default_factory=dict)  # message id -> Message


def projects_dir():
    """Claude Code's transcript root: `projects/` in `CLAUDE_CONFIG_DIR` when that is set and not empty, else
    in Claude Code's default directory in the home directory."""
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(config_dir) if config_dir else Path.home() / ".claude") / "projects"


def session_files(session_id):
    """The main transcript files of a session, whatever project directory Claude Code put them in."""
    safe_id = sanitize_session_id(session_id)
    return sorted(projects_dir().glob(f"*/{safe_id}.jsonl"))


def subagent_sources(main_path):
    """The subagent files of the session whose main file is `main_path`, each named by the `agentType` of its
    `.meta.json` file (`unknown agent` when that is missing or unusable)."""
    directory = Path(main_path).with_suffix("") / "subagents"
    return [Source(path, "subagent", _agent_type(path)) for path in sorted(directory.rglob("*.jsonl"))]


def _agent_type(path):
    try:
        meta = json.loads(saferead.read_text(path.with_suffix(".meta.json"), _MAX_META_BYTES))
        agent_type = meta.get("agentType")
    except (saferead.UnsafeFileReadError, ValueError, AttributeError):
        return _UNKNOWN_AGENT
    return agent_type if isinstance(agent_type, str) and agent_type else _UNKNOWN_AGENT


def read_sources(sources):
    """Read every source in order into one `Transcripts`; `MeasureError` for anything that cannot be trusted."""
    result = Transcripts()
    seen_tool_ids = set()
    for index, source in enumerate(sources):
        _read_source(index, source, result, seen_tool_ids)
    return result


def _read_source(index, source, result, seen_tool_ids):
    try:
        text = saferead.read_text(source.path, MAX_TRANSCRIPT_BYTES)
    except saferead.UnsafeFileReadError as exc:
        raise MeasureError(f"{source.path}: cannot read the transcript: {exc}") from exc
    lines = text.split("\n")
    unfinished_tail = lines.pop()  # "" when the file ends with a line ending, which does not parse and is skipped
    lines_to_read = [(number, line, True) for number, line in enumerate(lines, 1)]
    lines_to_read.append((len(lines) + 1, unfinished_tail, False))
    version = _UNKNOWN
    ask_ids = set()
    for number, line, has_line_ending in lines_to_read:
        try:
            entry = json.loads(line)
        except ValueError:
            if not has_line_ending:
                continue
            entry = None
        if not isinstance(entry, dict):
            raise MeasureError(f"{source.path}:{number}: line is not a JSON object (Claude Code {version})")
        if isinstance(entry.get("version"), str):
            version = entry["version"]
        _read_entry(entry, index, source, f"{source.path}:{number}", version, result, seen_tool_ids, ask_ids)


def _read_entry(entry, index, source, where, version, result, seen_tool_ids, ask_ids):
    entry_type = entry.get("type")
    if entry_type == "assistant":
        ts_ms = _counted_entry_time(entry, where, version)
        _count_message(entry, ts_ms, index, where, version, result, seen_tool_ids, ask_ids)
        result.events.append(Event(ts_ms, False, index))
    elif entry_type == "user" and not _is_technical(entry):
        ts_ms = _timestamp_ms(entry.get("timestamp"))
        if ts_ms is not None:
            human = source.kind == "main" and _is_human_input(entry, ask_ids)
            result.events.append(Event(ts_ms, human, index))


def _is_technical(entry):
    """An entry Claude Code writes for itself, just before the human's own entry (a command caveat, a reminder, a
    compact summary): it has no `origin` and is flagged `isMeta` or `isCompactSummary`. It is no event: the
    entry after it decides whether the gap before was waiting for a human."""
    return not entry.get("origin") and bool(entry.get("isMeta") or entry.get("isCompactSummary"))


def _timestamp_ms(value):
    """Whole milliseconds since the epoch of an ISO time with a time zone, else `None`."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    return (moment - _EPOCH) // _MILLISECOND


def _is_human_input(entry, ask_ids):
    """What a human wrote or answered: a user entry whose `origin.kind` is `human`, a command typed in the
    session (`!` or `/`, which carry no origin), or the tool result that answers an `AskUserQuestion`.
    Task notifications and messages from agents have their own origin kind; a prompt without an origin (a
    headless session's) is not a human waiting."""
    origin = entry.get("origin")
    if isinstance(origin, dict) and origin.get("kind") == "human":
        return True
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return content.startswith(_HUMAN_COMMAND_PREFIXES)
    if isinstance(content, list):
        return any(
            isinstance(block, dict) and block.get("type") == "tool_result" and block.get("tool_use_id") in ask_ids
            for block in content
        )
    return False


def _fail(where, version, reason):
    raise MeasureError(f"{where}: cannot read an assistant entry (Claude Code {version}): {reason}")


def _counted_entry_time(entry, where, version):
    ts_ms = _timestamp_ms(entry.get("timestamp"))
    if ts_ms is None:
        _fail(where, version, "timestamp is missing or not an ISO time with a time zone")
    return ts_ms


def _is_count(value):
    return type(value) is int and value >= 0


def _count_message(entry, ts_ms, index, where, version, result, seen_tool_ids, ask_ids):
    message = entry.get("message")
    if not isinstance(message, dict):
        _fail(where, version, "message is missing or not an object")
    message_id = message.get("id")
    if not isinstance(message_id, str) or not message_id:
        _fail(where, version, "message.id is missing or not a non-empty string")
    usage = message.get("usage")
    if not isinstance(usage, dict):
        _fail(where, version, "message.usage is missing or not an object")
    for name in _USAGE_FIELDS:
        if not _is_count(usage.get(name)):
            _fail(where, version, f"message.usage.{name} is missing or not a non-negative integer")
    content = message.get("content")
    if not isinstance(content, list):
        _fail(where, version, "message.content is missing or not a list")
    tool_ids = []
    for block in content:
        if not isinstance(block, dict):
            _fail(where, version, "message.content has an entry that is not an object")
        if block.get("type") == "tool_use":
            tool_id = block.get("id")
            if not isinstance(tool_id, str) or not tool_id:
                _fail(where, version, "a tool_use block has no string id")
            tool_ids.append(tool_id)
            if block.get("name") == "AskUserQuestion":
                ask_ids.add(tool_id)

    counted = result.messages.get(message_id)
    if counted is None:
        counted = result.messages[message_id] = Message(
            message_id, ts_ms, {name: 0 for name in _USAGE_FIELDS}, source=index
        )
    counted.ts_ms = min(counted.ts_ms, ts_ms)
    for name in _USAGE_FIELDS:
        counted.usage[name] = max(counted.usage[name], usage[name])
    for tool_id in tool_ids:
        if tool_id not in seen_tool_ids:
            seen_tool_ids.add(tool_id)
            counted.tool_ids.add(tool_id)
