"""Builders for Claude Code transcript fixtures (not collected by pytest). Entries follow the shape the real
files have; every value is invented.
"""

import json
from datetime import datetime, timedelta, timezone

BASE = datetime(2030, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
VERSION = "9.9.9"


def iso(seconds):
    """The transcript timestamp `seconds` after `BASE`."""
    moment = BASE + timedelta(seconds=seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def git_time(seconds):
    """The same moment the way git prints a committer date (UTC offset, whole seconds)."""
    return (BASE + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%S+0000")


def usage(input_tokens=1, output_tokens=2, cache_creation=3, cache_read=4):
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_creation_input_tokens": cache_creation,
        "cache_read_input_tokens": cache_read,
    }


def tool_use(tool_id, name="Bash", **tool_input):
    return {"type": "tool_use", "id": tool_id, "name": name, "input": tool_input}


def bash(tool_id, command):
    return tool_use(tool_id, "Bash", command=command)


def tool_result(tool_id, text="ok"):
    return {"type": "tool_result", "tool_use_id": tool_id, "content": text}


def assistant(seconds, message_id="msg-1", *, content=None, token_usage=None, version=VERSION, **entry_extra):
    entry = {
        "type": "assistant",
        "timestamp": iso(seconds),
        "version": version,
        "message": {
            "id": message_id,
            "role": "assistant",
            "content": [{"type": "text", "text": "x"}] if content is None else content,
            "usage": token_usage or usage(),
        },
    }
    entry.update(entry_extra)
    return entry


def user(seconds, text="typed text", *, origin=None, content=None, version=VERSION, **entry_extra):
    """A user entry: `text` as a string content, or `content` (a list of blocks) when given."""
    entry = {
        "type": "user",
        "timestamp": iso(seconds),
        "version": version,
        "message": {"role": "user", "content": text if content is None else content},
    }
    if origin is not None:
        entry["origin"] = origin
    entry.update(entry_extra)
    return entry


def human(seconds, text="typed text"):
    return user(seconds, text, origin={"kind": "human"})


def result_entry(seconds, *tool_ids, **entry_extra):
    return user(seconds, content=[tool_result(tool_id) for tool_id in tool_ids], toolUseResult={}, **entry_extra)


def write_jsonl(path, entries, *, tail=""):
    """Write `entries` one per line, each ending in a newline, then `tail` as is (a last line without one)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(entry) + "\n" for entry in entries) + tail, encoding="utf-8")
    return path


def ms(seconds):
    """`seconds` after `BASE` as the whole milliseconds since the epoch the engine works in."""
    return round(BASE.timestamp() * 1000) + round(seconds * 1000)
