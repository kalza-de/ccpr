"""Reading Claude Code transcripts: what is counted, how strictly, and which entries are a human's input."""

import json
from pathlib import Path

import pytest

from ccpr.engine import transcripts
from ccpr.engine.transcripts import MeasureError, Source

from _transcript_test_helpers import (
    assistant,
    bash,
    human,
    ms,
    result_entry,
    tool_use,
    usage,
    user,
    write_jsonl,
)

CANARY = "canary-secret-text"


@pytest.fixture(autouse=True)
def _config_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-config"))


def _main(tmp_path, entries, *, name="session-1", tail=""):
    return Source(write_jsonl(tmp_path / f"{name}.jsonl", entries, tail=tail), "main", None)


def _read(*sources):
    return transcripts.read_sources(list(sources))


# --- counting ------------------------------------------------------------------------------------------------


def test_message_written_as_several_lines_counts_usage_once(tmp_path):
    entries = [assistant(1, "msg-a", token_usage=usage(10, 20, 30, 40)) for _ in range(3)]

    result = _read(_main(tmp_path, entries))

    assert list(result.messages) == ["msg-a"]
    assert result.messages["msg-a"].usage == usage(10, 20, 30, 40)


def test_usage_of_a_message_is_the_largest_value_per_field(tmp_path):
    entries = [
        assistant(1, "msg-a", token_usage=usage(1, 50, 3, 4)),
        assistant(2, "msg-a", token_usage=usage(9, 20, 3, 4)),
    ]

    result = _read(_main(tmp_path, entries))

    assert result.messages["msg-a"].usage == usage(9, 50, 3, 4)


def test_message_time_is_the_earliest_of_its_lines(tmp_path):
    entries = [assistant(5, "msg-a"), assistant(2, "msg-a")]

    result = _read(_main(tmp_path, entries))

    assert result.messages["msg-a"].ts_ms == ms(2)


def test_tool_use_blocks_spread_over_lines_count_once_each(tmp_path):
    entries = [
        assistant(1, "msg-a", content=[tool_use("t1")]),
        assistant(2, "msg-a", content=[tool_use("t1"), tool_use("t2")]),
        assistant(3, "msg-a", content=[{"type": "text", "text": "x"}]),
    ]

    result = _read(_main(tmp_path, entries))

    assert result.messages["msg-a"].tool_ids == {"t1", "t2"}


def test_same_message_id_in_two_files_counts_once(tmp_path):
    first = _main(tmp_path, [assistant(1, "msg-a", content=[tool_use("t1")])], name="s1")
    second = _main(tmp_path, [assistant(1, "msg-a", content=[tool_use("t1")])], name="s2")

    result = _read(first, second)

    assert list(result.messages) == ["msg-a"]
    assert result.messages["msg-a"].tool_ids == {"t1"}
    assert result.messages["msg-a"].source == 0


def test_same_tool_id_in_two_messages_counts_once(tmp_path):
    entries = [assistant(1, "msg-a", content=[tool_use("t1")]), assistant(2, "msg-b", content=[tool_use("t1")])]

    result = _read(_main(tmp_path, entries))

    assert result.messages["msg-a"].tool_ids == {"t1"}
    assert result.messages["msg-b"].tool_ids == set()


def test_message_with_zero_usage_still_counts_as_a_message(tmp_path):
    result = _read(_main(tmp_path, [assistant(1, "msg-a", token_usage=usage(0, 0, 0, 0))]))

    assert result.messages["msg-a"].usage == usage(0, 0, 0, 0)


def test_unknown_entry_types_are_ignored_even_when_they_look_broken(tmp_path):
    entries = [
        {"type": "api-request-blob", "message": "no usage, no timestamp"},
        {"type": "file-history-snapshot"},
        {"no-type": True},
        assistant(1, "msg-a"),
    ]

    result = _read(_main(tmp_path, entries))

    assert list(result.messages) == ["msg-a"]
    assert len(result.events) == 1


def test_entries_without_a_usable_timestamp_are_no_events_for_user_entries(tmp_path):
    broken = user(1, "x", origin={"kind": "human"})
    broken["timestamp"] = "not a time"

    result = _read(_main(tmp_path, [broken, human(2)]))

    assert [event.ts_ms for event in result.events] == [ms(2)]


# --- strictness ----------------------------------------------------------------------------------------------


def _without(entry, *path):
    target = entry
    for key in path[:-1]:
        target = target[key]
    del target[path[-1]]
    return entry


def _set(entry, value, *path):
    target = entry
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return entry


BROKEN_ENTRIES = {
    "timestamp-missing": lambda e: _without(e, "timestamp"),
    "timestamp-not-iso": lambda e: _set(e, "yesterday", "timestamp"),
    "timestamp-without-zone": lambda e: _set(e, "2030-01-01T10:00:00", "timestamp"),
    "timestamp-not-a-string": lambda e: _set(e, 12, "timestamp"),
    "message-missing": lambda e: _without(e, "message"),
    "message-not-an-object": lambda e: _set(e, [CANARY], "message"),
    "id-missing": lambda e: _without(e, "message", "id"),
    "id-empty": lambda e: _set(e, "", "message", "id"),
    "id-not-a-string": lambda e: _set(e, 5, "message", "id"),
    "usage-missing": lambda e: _without(e, "message", "usage"),
    "usage-not-an-object": lambda e: _set(e, CANARY, "message", "usage"),
    "input-missing": lambda e: _without(e, "message", "usage", "input_tokens"),
    "output-missing": lambda e: _without(e, "message", "usage", "output_tokens"),
    "cache-creation-missing": lambda e: _without(e, "message", "usage", "cache_creation_input_tokens"),
    "cache-read-missing": lambda e: _without(e, "message", "usage", "cache_read_input_tokens"),
    "input-string": lambda e: _set(e, CANARY, "message", "usage", "input_tokens"),
    "output-negative": lambda e: _set(e, -1, "message", "usage", "output_tokens"),
    "cache-read-bool": lambda e: _set(e, True, "message", "usage", "cache_read_input_tokens"),
    "cache-creation-float": lambda e: _set(e, 1.5, "message", "usage", "cache_creation_input_tokens"),
    "content-missing": lambda e: _without(e, "message", "content"),
    "content-not-a-list": lambda e: _set(e, CANARY, "message", "content"),
    "content-block-not-an-object": lambda e: _set(e, [CANARY], "message", "content"),
    "tool-use-without-id": lambda e: _set(e, [{"type": "tool_use", "name": CANARY}], "message", "content"),
    "tool-use-id-empty": lambda e: _set(e, [{"type": "tool_use", "id": "", "name": CANARY}], "message", "content"),
    "tool-use-id-not-a-string": lambda e: _set(
        e, [{"type": "tool_use", "id": 7, "name": CANARY}], "message", "content"
    ),
}


@pytest.mark.parametrize("name", sorted(BROKEN_ENTRIES))
def test_a_counted_entry_that_cannot_be_read_fails_with_file_line_and_version_and_no_content(tmp_path, name):
    entry = assistant(2, "msg-a", version="1.2.3", note=CANARY)
    BROKEN_ENTRIES[name](entry)
    source = _main(tmp_path, [assistant(1, "msg-ok", version="1.2.3"), entry])

    with pytest.raises(MeasureError) as caught:
        _read(source)

    message = str(caught.value)
    assert f"{source.path}:2:" in message
    assert "Claude Code 1.2.3" in message
    assert CANARY not in message
    assert "\n" not in message


def test_the_version_comes_from_the_entry_else_from_an_earlier_line_else_unknown(tmp_path):
    no_version = assistant(2, "msg-a", version=None)
    del no_version["version"]
    del no_version["message"]["usage"]
    earlier = _main(tmp_path, [assistant(1, "msg-ok", version="4.5.6"), no_version], name="earlier")
    alone = _main(tmp_path, [no_version], name="alone")

    with pytest.raises(MeasureError, match="Claude Code 4.5.6"):
        _read(earlier)
    with pytest.raises(MeasureError, match="Claude Code unknown"):
        _read(alone)


def test_a_line_in_the_middle_that_is_not_json_fails_naming_file_line_and_version(tmp_path):
    source = _main(tmp_path, [assistant(1, "msg-a", version="1.2.3")], tail=f"{CANARY} {{broken\n")
    path = source.path
    path.write_text(path.read_text() + json.dumps(assistant(3, "msg-b")) + "\n")

    with pytest.raises(MeasureError) as caught:
        _read(source)

    message = str(caught.value)
    assert f"{path}:2:" in message and "Claude Code 1.2.3" in message
    assert CANARY not in message


def test_a_line_that_is_json_but_not_an_object_fails(tmp_path):
    source = _main(tmp_path, [assistant(1, "msg-a")], tail="[1, 2]\n")

    with pytest.raises(MeasureError, match=r":2: .*not a JSON object"):
        _read(source)


def test_an_unreadable_last_line_with_a_line_ending_fails(tmp_path):
    source = _main(tmp_path, [assistant(1, "msg-a")], tail='{"type": "assis\n')

    with pytest.raises(MeasureError, match=r":2: "):
        _read(source)


def test_an_unreadable_last_line_without_a_line_ending_is_passed_over(tmp_path):
    source = _main(tmp_path, [assistant(1, "msg-a")], tail='{"type": "assis')

    result = _read(source)

    assert list(result.messages) == ["msg-a"]


def test_a_last_line_without_a_line_ending_that_parses_is_counted(tmp_path):
    source = _main(tmp_path, [assistant(1, "msg-a")], tail=json.dumps(assistant(2, "msg-b")))

    result = _read(source)

    assert sorted(result.messages) == ["msg-a", "msg-b"]


def test_a_file_that_cannot_be_read_fails_naming_it(tmp_path):
    source = Source(tmp_path / "missing.jsonl", "main", None)

    with pytest.raises(MeasureError, match="missing.jsonl"):
        _read(source)


def test_a_symlinked_transcript_is_refused(tmp_path):
    real = write_jsonl(tmp_path / "real.jsonl", [assistant(1, "msg-a")])
    link = tmp_path / "link.jsonl"
    link.symlink_to(real)

    with pytest.raises(MeasureError, match="link.jsonl"):
        _read(Source(link, "main", None))


# --- human input ---------------------------------------------------------------------------------------------


def _human_flags(tmp_path, entries, kind="main"):
    source = Source(write_jsonl(tmp_path / "s.jsonl", entries), kind, None)
    return [event.human for event in _read(source).events]


def test_a_user_entry_with_origin_human_is_human_input(tmp_path):
    assert _human_flags(tmp_path, [human(1)]) == [True]


def test_a_task_notification_is_no_human_input(tmp_path):
    entry = user(1, "<task-notification>done</task-notification>", origin={"kind": "task-notification"})

    assert _human_flags(tmp_path, [entry]) == [False]


def test_a_message_from_an_agent_is_no_human_input(tmp_path):
    entry = user(1, "report", origin={"kind": "peer"}, isMeta=True)

    assert _human_flags(tmp_path, [entry]) == [False]


def test_a_prompt_without_an_origin_is_no_human_input(tmp_path):
    assert _human_flags(tmp_path, [user(1, "headless prompt")]) == [False]


def test_a_technical_entry_without_an_origin_is_no_event(tmp_path):
    entries = [
        user(1, "summary", isCompactSummary=True),
        user(2, "<local-command-caveat>c</local-command-caveat>", isMeta=True),
        user(3, "<system-reminder>r", isMeta=True),
        human(4),
    ]

    result = _read(Source(write_jsonl(tmp_path / "s.jsonl", entries), "main", None))

    assert [event.ts_ms for event in result.events] == [ms(4)]


@pytest.mark.parametrize("extra", [{"isMeta": True}, {"isCompactSummary": True}])
def test_a_meta_or_compact_entry_with_an_origin_stays_an_event(tmp_path, extra):
    entries = [user(1, "n", origin={"kind": "task-notification"}, **extra)]

    assert _human_flags(tmp_path, entries) == [False]


@pytest.mark.parametrize("text", ["<bash-input>ls</bash-input>", "<command-name>/clear</command-name>"])
def test_a_command_the_human_typed_in_the_session_is_human_input(tmp_path, text):
    assert _human_flags(tmp_path, [user(1, text)]) == [True]


@pytest.mark.parametrize(
    "text", ["<bash-stdout>out</bash-stdout>", "<local-command-caveat>c</local-command-caveat>", "<system-reminder>r"]
)
def test_command_output_and_reminders_are_no_human_input(tmp_path, text):
    assert _human_flags(tmp_path, [user(1, text)]) == [False]


def test_the_answer_to_an_ask_user_question_is_human_input_and_other_tool_results_are_not(tmp_path):
    entries = [
        assistant(1, "msg-a", content=[tool_use("ask-1", "AskUserQuestion"), bash("b-1", "ls")]),
        result_entry(2, "b-1"),
        result_entry(3, "ask-1"),
        result_entry(4, "unknown-id"),
    ]

    assert _human_flags(tmp_path, entries) == [False, False, True, False]


def test_an_answer_to_a_question_asked_in_another_file_is_not_matched(tmp_path):
    asker = Source(
        write_jsonl(tmp_path / "a.jsonl", [assistant(1, "msg-a", content=[tool_use("ask-1", "AskUserQuestion")])]),
        "main",
        None,
    )
    other = Source(write_jsonl(tmp_path / "b.jsonl", [result_entry(2, "ask-1")]), "main", None)

    result = _read(asker, other)

    assert [event.human for event in result.events] == [False, False]


def test_nothing_in_a_subagent_file_is_human_input(tmp_path):
    entries = [
        human(1),
        assistant(2, "msg-a", content=[tool_use("ask-1", "AskUserQuestion")]),
        result_entry(3, "ask-1"),
        user(4, "<bash-input>x</bash-input>"),
    ]

    assert _human_flags(tmp_path, entries, kind="subagent") == [False, False, False, False]


def test_events_carry_their_time_and_source_index(tmp_path):
    first = _main(tmp_path, [assistant(1.5, "msg-a")], name="s1")
    second = _main(tmp_path, [human(2)], name="s2")

    result = _read(first, second)

    assert [(event.ts_ms, event.source) for event in result.events] == [(ms(1.5), 0), (ms(2), 1)]


# --- where transcripts are ----------------------------------------------------------------------------------


def test_claude_config_dir_selects_the_transcript_root(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "somewhere"))

    assert transcripts.projects_dir() == tmp_path / "somewhere" / "projects"


@pytest.mark.parametrize("value", [None, ""])
def test_without_a_claude_config_dir_the_default_directory_in_home_is_used(monkeypatch, tmp_path, value):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    if value is None:
        monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    else:
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", value)

    assert transcripts.projects_dir() == Path.home() / ".claude" / "projects"
    assert Path.home() == tmp_path / "home"


def test_a_session_is_found_in_any_project_directory_by_its_id(tmp_path):
    root = transcripts.projects_dir()
    write_jsonl(root / "-one-project" / "session-1.jsonl", [assistant(1)])
    write_jsonl(root / "-another" / "session-2.jsonl", [assistant(1)])

    assert transcripts.session_files("session-1") == [root / "-one-project" / "session-1.jsonl"]
    assert transcripts.session_files("session-9") == []


def test_session_files_rejects_an_unsafe_id():
    with pytest.raises(Exception, match="session_id"):
        transcripts.session_files("../x")


def test_subagent_files_get_their_agent_type_from_the_meta_file_else_unknown(tmp_path):
    main = write_jsonl(tmp_path / "session-1.jsonl", [assistant(1)])
    subs = tmp_path / "session-1" / "subagents"
    write_jsonl(subs / "agent-a.jsonl", [assistant(2, "msg-b")])
    (subs / "agent-a.meta.json").write_text(json.dumps({"agentType": "builder"}))
    write_jsonl(subs / "agent-b.jsonl", [assistant(3, "msg-c")])
    write_jsonl(subs / "nested" / "agent-c.jsonl", [assistant(4, "msg-d")])
    (subs / "nested" / "agent-c.meta.json").write_text("{not json")
    write_jsonl(subs / "agent-d.jsonl", [assistant(5, "msg-e")])
    (subs / "agent-d.meta.json").write_text(json.dumps({"agentType": ""}))

    found = transcripts.subagent_sources(main)

    assert [(s.path.name, s.kind, s.agent) for s in found] == [
        ("agent-a.jsonl", "subagent", "builder"),
        ("agent-b.jsonl", "subagent", "unknown agent"),
        ("agent-d.jsonl", "subagent", "unknown agent"),
        ("agent-c.jsonl", "subagent", "unknown agent"),
    ]


def test_a_session_without_subagents_has_no_subagent_sources(tmp_path):
    assert transcripts.subagent_sources(write_jsonl(tmp_path / "session-1.jsonl", [assistant(1)])) == []


def _broken_user_entry(seconds, **message_fields):
    entry = user(seconds, "x")
    entry["message"] = message_fields
    return entry


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(lambda: _broken_user_entry(2), id="message-without-content"),
        pytest.param(lambda: _broken_user_entry(2, content=None), id="content-null"),
        pytest.param(lambda: _broken_user_entry(2, content=5), id="content-a-number"),
        pytest.param(lambda: _broken_user_entry(2, content=["ask-1", None]), id="blocks-not-objects"),
        pytest.param(
            lambda: _broken_user_entry(2, content=[{"type": "text", "tool_use_id": "ask-1"}]), id="block-not-a-result"
        ),
        pytest.param(lambda: {**user(2, "x"), "message": "typed"}, id="message-not-an-object"),
        pytest.param(lambda: {**user(2, "x"), "message": None}, id="message-null"),
    ],
)
def test_a_user_entry_whose_content_has_no_usable_shape_is_an_event_but_no_human_input(tmp_path, build):
    entries = [assistant(1, "msg-a", content=[tool_use("ask-1", "AskUserQuestion")]), build()]

    assert _human_flags(tmp_path, entries) == [False, False]


def test_an_entry_of_another_type_is_no_event_even_with_a_time(tmp_path):
    entries = [{**user(1, "x"), "type": "system"}, {**human(2), "type": "attachment"}, human(3)]

    result = _read(_main(tmp_path, entries))

    assert [event.ts_ms for event in result.events] == [ms(3)]


@pytest.mark.parametrize("meta", ["[]", "null", '"builder"', '{"agentType": 5}', '{"agentType": ["builder"]}'])
def test_a_meta_file_that_is_no_object_or_has_no_string_agent_type_gives_the_unknown_agent(tmp_path, meta):
    main = write_jsonl(tmp_path / "session-1.jsonl", [assistant(1)])
    subs = tmp_path / "session-1" / "subagents"
    write_jsonl(subs / "agent-a.jsonl", [assistant(2, "msg-b")])
    (subs / "agent-a.meta.json").write_text(meta)

    assert [source.agent for source in transcripts.subagent_sources(main)] == ["unknown agent"]
