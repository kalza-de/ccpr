"""Finding the sessions of a run that was started before sessions were recorded: through the `ccpr` calls that
name the run in the transcripts of this project."""

import json
import re

import pytest

from ccpr.engine import runsessions, transcripts

from _engine_test_helpers import init_repo
from _transcript_test_helpers import assistant, bash, human, result_entry, tool_use, write_jsonl

RUN = "change-ab12"


def encode(path):
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


@pytest.fixture
def project(tmp_path):
    return init_repo(tmp_path / "project")


@pytest.fixture(autouse=True)
def _config_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-config"))


def _session(project, session_id, entries, *, directory=None):
    folder = transcripts.projects_dir() / (directory or encode(project.resolve()))
    return write_jsonl(folder / f"{session_id}.jsonl", entries)


def _call(command, tool_id="t1"):
    return assistant(1, f"msg-{tool_id}", content=[bash(tool_id, command)])


def _found(project):
    return [path.stem for path in runsessions.sessions_naming_run(project, RUN)]


@pytest.mark.parametrize(
    "command",
    [
        f"ccpr step done plan --run {RUN}",
        f"ccpr step done plan --run={RUN}",
        f"ccpr gate --run {RUN} --judge 'exit[0]=pass'",
        f"ccpr gate-manual --run {RUN} --judge x=pass",
        f"ccpr outcome bug --run {RUN}",
        f"ccpr decide d1 retry --run {RUN}",
        f"ccpr sprint run --run {RUN}",
        f"ccpr runs select {RUN}",
        f"ccpr runs take-over {RUN}",
        f"ccpr runs abandon {RUN} --reason x",
        f"ccpr runs land --run {RUN}",
        f"ccpr runs bind IC-1 --run {RUN}",
        f"cd /somewhere && ccpr step done plan --run {RUN}",
        f"git status; ccpr gate --run {RUN}",
        f"ccpr gate --run {RUN} | tail -5",
        f"true || ccpr gate --run {RUN}",
        f"echo hi | ccpr gate --run {RUN}",
        f"echo hi\nccpr gate --run {RUN}",
    ],
)
def test_a_ccpr_call_that_changes_the_run_names_it(project, command):
    _session(project, "session-1", [_call(command)])

    assert _found(project) == ["session-1"]


def _raw_line(command, character):
    line = json.dumps(_call(f"{command} # a{character}b"), ensure_ascii=False)
    assert character in line
    return line


@pytest.mark.parametrize("character", ["\u0085", "\u2028", "\u2029"])
def test_a_call_in_a_line_with_a_raw_separator_character_is_found(project, character):
    line = _raw_line(f"ccpr step done plan --run {RUN}", character)
    write_jsonl(transcripts.projects_dir() / encode(project.resolve()) / "session-1.jsonl", [], tail=line + "\n")

    assert character in (transcripts.projects_dir() / encode(project.resolve()) / "session-1.jsonl").read_text("utf-8")
    assert _found(project) == ["session-1"]



@pytest.mark.parametrize(
    "command",
    [
        f"caffeinate -i ccpr gate --run {RUN}",
        f"caffeinate ccpr gate --run {RUN}",
        f"caffeinate -dimsu ccpr step done plan --run {RUN}",
        f"caffeinate -i -t 3600 ccpr gate --run {RUN}",
        f"caffeinate -w 4242 ccpr outcome bug --run {RUN}",
        f"CCPR_SESSION_ID=abc ccpr gate --run {RUN}",
        f"A=1 B='two words' ccpr gate --run {RUN}",
        f"CCPR_SESSION_ID=abc caffeinate -i ccpr gate --run {RUN}",
        f"cd /somewhere && caffeinate -i ccpr runs select {RUN}",
    ],
)
def test_a_ccpr_call_behind_an_env_assignment_or_caffeinate_names_the_run(project, command):
    _session(project, "session-1", [_call(command)])

    assert _found(project) == ["session-1"]


def test_a_wrapped_runs_start_whose_result_names_the_run_is_matched(project):
    entries = [_call("caffeinate -i ccpr runs start change", "start-1"), result_entry(2, "start-1")]
    entries[1]["message"]["content"][0]["content"] = f"started {RUN}  change@1  phase=plan iteration=0"
    _session(project, "session-1", entries)

    assert _found(project) == ["session-1"]


def test_a_wrapped_call_without_a_run_whose_result_names_the_run_is_matched(project):
    _call_with_result(project, "caffeinate -i ccpr gate --json", _run_field(RUN))

    assert _found(project) == ["session-1"]


@pytest.mark.parametrize(
    "command",
    [
        f"echo ccpr gate --run {RUN}",
        f"echo caffeinate -i ccpr gate --run {RUN}",
        f"caffeinate -i echo ccpr gate --run {RUN}",
        f"caffeinate -i git log --grep {RUN}",
        f"caffeinate -i -- ccpr gate --run {RUN}",
        f"caffeinate -t ccpr gate --run {RUN}",
        f"nice -n 5 ccpr gate --run {RUN}",
        f"env CCPR_SESSION_ID=abc ccpr gate --run {RUN}",
        f"A=1 echo ccpr gate --run {RUN}",
        f"A=1 caffeinate -i ccpr gate --run change-ffff && echo {RUN}",
        f"caffeinate -i ccpr status --run {RUN}",
        f"A=1 B ccpr gate --run {RUN}",
        "caffeinate -i ccpr runs start change",
        "A=1; echo ccpr",
        "A=1 B=2; echo ccpr",
        "caffeinate; echo ccpr",
        "caffeinate -i -t; echo ccpr",
    ],
)
def test_a_wrapper_that_is_not_an_env_assignment_or_caffeinate_leaves_the_call_unmatched(project, command):
    _session(project, "session-1", [_call(command)])

    assert _found(project) == []


@pytest.mark.parametrize(
    "result",
    [
        f"some other output\nstarted {RUN}  change@1  phase=plan iteration=0\nmore output",
        f'{{\n  "run": "{RUN}",\n  "recipe": "change"\n}}',
    ],
)
def test_a_runs_start_whose_result_names_the_run_is_matched(project, result):
    entries = [_call("ccpr runs start change --work-item IC-1", "start-1"), result_entry(2, "start-1")]
    entries[1]["message"]["content"][0]["content"] = [{"type": "text", "text": result}]
    _session(project, "session-1", entries)

    assert _found(project) == ["session-1"]


def test_a_runs_start_result_given_as_a_plain_string_is_matched(project):
    entries = [_call("ccpr runs start change", "start-1"), result_entry(2, "start-1")]
    entries[1]["message"]["content"][0]["content"] = f"started {RUN}  change@1  phase=plan iteration=0"
    _session(project, "session-1", entries)

    assert _found(project) == ["session-1"]


def test_a_runs_start_that_started_another_run_is_not_matched(project):
    entries = [_call("ccpr runs start change", "start-1"), result_entry(2, "start-1")]
    entries[1]["message"]["content"][0]["content"] = "started change-ffff  change@1  phase=plan iteration=0"
    _session(project, "session-1", entries)

    assert _found(project) == []


def test_a_result_that_names_the_run_for_another_tool_call_is_not_a_start(project):
    entries = [_call("cat notes.md", "cat-1"), result_entry(2, "cat-1")]
    entries[1]["message"]["content"][0]["content"] = f"started {RUN}  change@1  phase=plan iteration=0"
    _session(project, "session-1", entries)

    assert _found(project) == []


def _call_with_result(project, command, result, session="session-1"):
    entries = [_call(command, "c-1"), result_entry(2, "c-1")]
    entries[1]["message"]["content"][0]["content"] = [{"type": "text", "text": result}]
    _session(project, session, entries)


def _run_field(run, indent=2):
    return f'{{\n{" " * indent}"run": "{run}",\n{" " * indent}"phase": "plan"\n}}'


@pytest.mark.parametrize(
    "command",
    [
        "ccpr step done plan --json",
        "ccpr gate --json --judge 'exit[0]=pass'",
        "ccpr runs land --json",
        "ccpr gate-manual --json --judge x=pass",
        "ccpr outcome bug --json",
        "ccpr decide d1 retry --json",
        "ccpr runs select --json",
        "ccpr runs select",
        "ccpr runs abandon --reason x --json",
        "cd /somewhere && ccpr step done plan --json",
    ],
)
def test_a_changing_call_without_a_run_whose_result_names_the_run_is_matched(project, command):
    _call_with_result(project, command, _run_field(RUN))

    assert _found(project) == ["session-1"]


def test_a_changing_call_without_a_run_whose_result_is_a_plain_string_is_matched(project):
    entries = [_call("ccpr step done plan --json", "c-1"), result_entry(2, "c-1")]
    entries[1]["message"]["content"][0]["content"] = _run_field(RUN)
    _session(project, "session-1", entries)

    assert _found(project) == ["session-1"]


@pytest.mark.parametrize(
    "command",
    [
        "ccpr step done plan --run change-ffff --json",
        "ccpr step done plan --run=change-ffff --json",
        "ccpr runs select change-ffff --json",
        "ccpr runs take-over change-ffff --json",
        "ccpr runs abandon change-ffff --json",
        "ccpr step done plan --run",
    ],
)
def test_a_call_that_names_another_run_is_not_matched_through_its_result(project, command):
    _call_with_result(project, command, _run_field(RUN))

    assert _found(project) == []


@pytest.mark.parametrize(
    "result",
    [
        _run_field("change-ffff"),
        _run_field(RUN, indent=4),
        f'[\n  {{\n    "run": "{RUN}"\n  }}\n]',
        f"commit abc\n\n    chore(ccpr): {RUN} close",
        f'  "run": "{RUN}-2",',
        f'text "run": "{RUN}"',
        f'  "item": "{RUN}"',
        "  run: " + RUN,
    ],
)
def test_a_result_that_does_not_carry_the_top_level_run_field_of_the_run_is_not_matched(project, result):
    _call_with_result(project, "ccpr step done plan --json", result)

    assert _found(project) == []


@pytest.mark.parametrize("command", ["ccpr status --json", "ccpr runs --json", "git log", f"cat {RUN}.json"])
def test_a_call_that_does_not_change_the_run_is_not_matched_through_its_result(project, command):
    _call_with_result(project, command, _run_field(RUN))

    assert _found(project) == []


def test_a_result_of_another_tool_call_with_the_run_field_is_not_matched(project):
    entries = [
        _call("ccpr step done plan --json", "c-1"),
        result_entry(2, "c-2"),
    ]
    entries[1]["message"]["content"][0]["content"] = _run_field(RUN)
    _session(project, "session-1", entries)

    assert _found(project) == []


@pytest.mark.parametrize(
    "command",
    [
        f"git log --grep={RUN}",
        f"cat .ccpr-state/runs/{RUN}.md",
        f"ccpr status --run {RUN}",
        f"ccpr runs --run {RUN}",
        f"ccpr item show IC-1 --run {RUN}",
        f"echo ccpr step done plan --run {RUN}",
        f"git step done --run {RUN}",
        f"ccpr step done plan --run change-ffff && echo {RUN}",
        f"ccpr runs select change-ffff # {RUN}",
        f"ccpr runs land {RUN}",
        f"ccpr item land --run {RUN}",
        "ccpr runs start change",
    ],
)
def test_a_command_that_only_reads_or_mentions_the_run_is_not_matched(project, command):
    _session(project, "session-1", [_call(command)])

    assert _found(project) == []


def test_a_run_id_in_text_or_in_another_tool_is_not_matched(project):
    entries = [
        human(1, f"please look at {RUN}"),
        assistant(2, "msg-a", content=[{"type": "text", "text": f"ccpr gate --run {RUN}"}]),
        assistant(3, "msg-b", content=[tool_use("t1", "Read", file_path=f"/x/{RUN}.md")]),
        assistant(4, "msg-c", content=[tool_use("t2", "Edit", command=f"ccpr gate --run {RUN}")]),
    ]
    _session(project, "session-1", entries)

    assert _found(project) == []


def _tool_block(**fields):
    return {"type": "tool_use", "name": "Bash", "id": "t0", **fields}


def _entry_line(content):
    """A transcript line; the `note` lets it past the scan's line prefilter, which looks for `ccpr`."""
    return json.dumps({"note": "ccpr", "message": {"content": content}})


UNUSABLE_LINES = {
    "json-but-no-object": '["ccpr"]',
    "no-message": '{"note": "ccpr"}',
    "message-not-an-object": '{"message": "ccpr"}',
    "content-a-string": '{"message": {"content": "ccpr"}}',
    "content-a-number": '{"note": "ccpr", "message": {"content": 5}}',
    "block-not-an-object": _entry_line(["ccpr", None]),
    "input-missing": _entry_line([_tool_block(description="ccpr")]),
    "input-null": _entry_line([_tool_block(input=None, description="ccpr")]),
    "input-not-an-object": _entry_line([_tool_block(input="ccpr")]),
    "command-missing": _entry_line([_tool_block(input={"description": "ccpr"})]),
    "command-not-a-string": _entry_line([_tool_block(input={"command": ["ccpr", "gate"]})]),
    "bare-ccpr-call": _entry_line([_tool_block(input={"command": "ccpr"})]),
    "bare-ccpr-runs-call": _entry_line([_tool_block(input={"command": "ccpr runs"})]),
    "result-content-null": _entry_line([{"type": "tool_result", "tool_use_id": "t0", "content": None}]),
    "result-content-not-text": _entry_line(
        [{"type": "tool_result", "tool_use_id": "t0", "content": ["x", {"type": "image"}, {"text": None}]}]
    ),
}


@pytest.mark.parametrize("unusable", sorted(UNUSABLE_LINES))
def test_a_line_that_is_no_usable_entry_does_not_hide_a_later_call_that_names_the_run(project, unusable):
    path = _session(project, "session-1", [_call(f"ccpr gate --run {RUN}")])
    path.write_text(UNUSABLE_LINES[unusable] + "\n" + path.read_text())

    assert _found(project) == ["session-1"]


@pytest.mark.parametrize("unusable", ["result-content-null", "result-content-not-text"])
def test_a_result_without_usable_text_names_no_run(project, unusable):
    start = _entry_line([_tool_block(input={"command": "ccpr runs start change"})])
    unnamed = _entry_line([_tool_block(id="t1", input={"command": "ccpr step done plan --json"})])
    path = _session(project, "session-1", [])
    path.write_text(
        "\n".join([start, unnamed, UNUSABLE_LINES[unusable], UNUSABLE_LINES[unusable].replace("t0", "t1")]) + "\n"
    )

    assert _found(project) == []


def test_a_block_that_is_no_bash_tool_call_or_no_tool_result_is_not_read_as_one(project):
    command = {"command": f"ccpr gate --run {RUN}"}
    lines = [
        _entry_line([{"type": "server_tool_use", "name": "Bash", "id": "t0", "input": command}]),
        _entry_line([_tool_block(input={"command": "ccpr runs start change"})]),
        _entry_line([{"type": "text", "tool_use_id": "t0", "content": f"started {RUN}  change@1"}]),
    ]
    path = _session(project, "session-1", [])
    path.write_text("\n".join(lines) + "\n")

    assert _found(project) == []


def test_lines_that_do_not_parse_are_skipped_not_fatal(project):
    path = _session(project, "session-1", [_call(f"ccpr gate --run {RUN}")])
    path.write_text(f"{{broken {RUN}\n" + path.read_text())

    assert _found(project) == ["session-1"]


def test_an_unbalanced_quote_in_a_command_is_still_read(project):
    _session(project, "session-1", [_call(f'ccpr gate --run {RUN} --judge "x=pass')])

    assert _found(project) == ["session-1"]


def test_the_sessions_are_listed_sorted_and_only_the_naming_ones(project):
    _session(project, "session-b", [_call(f"ccpr gate --run {RUN}")])
    _session(project, "session-a", [_call(f"ccpr gate --run {RUN}")])
    _session(project, "session-c", [_call("ccpr status")])

    assert _found(project) == ["session-a", "session-b"]


def test_a_worktree_directory_of_this_project_is_scanned_and_a_sibling_project_is_not(project):
    main = encode(project.resolve())
    _session(project, "z-in-main", [_call(f"ccpr gate --run {RUN}")])
    _session(project, "a-in-worktree", [_call(f"ccpr gate --run {RUN}")], directory=f"{main}--ccpr-worktrees-{RUN}")
    _session(project, "sibling", [_call(f"ccpr gate --run {RUN}")], directory=f"{main}-other")
    _session(
        project, "sibling-worktree", [_call(f"ccpr gate --run {RUN}")], directory=f"{main}-other--ccpr-worktrees-x"
    )
    _session(project, "elsewhere", [_call(f"ccpr gate --run {RUN}")], directory="-somewhere-else")

    assert _found(project) == ["a-in-worktree", "z-in-main"]


def test_only_main_session_files_are_scanned_not_subagent_files(project):
    _session(project, "session-1", [_call("ccpr status")])
    folder = transcripts.projects_dir() / encode(project.resolve()) / "session-1" / "subagents"
    write_jsonl(folder / "agent-a.jsonl", [_call(f"ccpr gate --run {RUN}")])

    assert _found(project) == []


def test_a_project_reached_through_a_symlink_is_found_under_either_spelling(tmp_path, project):
    link = tmp_path / "link"
    link.symlink_to(project)
    _session(project, "by-real-path", [_call(f"ccpr gate --run {RUN}")], directory=encode(project.resolve()))
    _session(project, "by-link-path", [_call(f"ccpr gate --run {RUN}")], directory=encode(link.absolute()))

    assert [p.stem for p in runsessions.sessions_naming_run(link, RUN)] == ["by-link-path", "by-real-path"]


def test_a_project_reached_from_a_worktree_still_scans_the_main_checkout_directory(project):
    from ccpr.engine import gitops

    _session(project, "session-1", [_call(f"ccpr gate --run {RUN}")])
    worktree = project.parent / "wt"
    gitops.run(project, ["commit", "--allow-empty", "-q", "-m", "x"])
    gitops.run(project, ["worktree", "add", "-q", str(worktree), "-b", "side"])

    assert [p.stem for p in runsessions.sessions_naming_run(worktree, RUN)] == ["session-1"]


def test_no_transcript_directory_gives_no_sessions(project):
    assert runsessions.sessions_naming_run(project, RUN) == []


def test_an_unreadable_transcript_is_skipped(project, tmp_path):
    _session(project, "good", [_call(f"ccpr gate --run {RUN}")])
    folder = transcripts.projects_dir() / encode(project.resolve())
    real = write_jsonl(tmp_path / "real.jsonl", [_call(f"ccpr gate --run {RUN}")])
    (folder / "linked.jsonl").symlink_to(real)

    assert _found(project) == ["good"]


def test_a_start_of_something_else_is_no_runs_start(project):
    entries = [_call("systemctl --user start ccpr", "start-1"), result_entry(2, "start-1")]
    entries[1]["message"]["content"][0]["content"] = f"started {RUN}  change@1  phase=plan iteration=0"
    _session(project, "session-1", entries)

    assert _found(project) == []
