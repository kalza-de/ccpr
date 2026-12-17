"""`ccpr runs measure <run>`: the report of a closed run from its transcripts, as text and JSON."""

import json
import os
import re
import subprocess

import pytest

from _cli_engine_test_helpers import make_project, run_ccpr
from _transcript_test_helpers import (
    assistant,
    bash,
    git_time,
    human,
    result_entry,
    tool_use,
    usage,
    write_jsonl,
)
from ccpr.engine import bindings

CANARY = "canary-secret-text"
SESSION = "session-1"


@pytest.fixture
def config_dir(tmp_path, monkeypatch):
    directory = tmp_path / "claude-config"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(directory))
    return directory


def _env(seconds, **extra):
    return {**os.environ, "GIT_COMMITTER_DATE": git_time(seconds), "GIT_AUTHOR_DATE": git_time(seconds), **extra}


def _closed_run(tmp_path, *, session_id=SESSION, extra_sessions=()):
    """A closed bugfix run whose engine commits are at 0, 10, 20 and 30 s after the base time, started in
    `session_id` (none: no session note is recorded). Returns `(project_root, run_id)`."""
    project_root = make_project(tmp_path)
    extra = {"CCPR_SESSION_ID": session_id} if session_id else {}
    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json", env=_env(0, **extra))
    run_id = json.loads(started.stdout)["run"]
    for extra_session in extra_sessions:
        bound = run_ccpr(project_root, "runs", "select", run_id, env=_env(5, CCPR_SESSION_ID=extra_session))
        assert bound.returncode == 0, bound.stderr
    assert run_ccpr(project_root, "step", "done", "investigate", env=_env(10)).returncode == 0
    assert run_ccpr(project_root, "outcome", "not_reproducible", env=_env(20)).returncode == 0
    closed = run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass", env=_env(30))
    assert closed.returncode == 0, closed.stderr
    return project_root, run_id


def _transcript(session_id, entries, *, folder="-some-project"):
    return write_jsonl(_projects() / folder / f"{session_id}.jsonl", entries)


def _projects():
    return __import__("pathlib").Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects"


def _measure(project_root, run_id, *flags):
    return run_ccpr(project_root, "runs", "measure", run_id, *flags, env={**os.environ})


def _typical_entries():
    return [
        assistant(2, "m1", token_usage=usage(10, 20, 30, 40), content=[bash("t1", "ls"), bash("t2", "ls")]),
        result_entry(4, "t1", "t2"),
        assistant(6, "m2", token_usage=usage(1, 2, 3, 4)),
        human(25),
        assistant(26, "m3", token_usage=usage(100, 200, 300, 400)),
    ]


def test_json_report_has_phases_agents_total_sessions_and_not_measured(tmp_path, config_dir):
    project_root, run_id = _closed_run(tmp_path)
    _transcript(SESSION, _typical_entries())

    result = _measure(project_root, run_id, "--json")

    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["run"] == run_id and report["complete"] is True and report["warnings"] == []
    assert report["sessions"] == [{"id": SESSION, "source": "recorded", "found": True}]
    assert [phase["phase"] for phase in report["phases"]] == ["triage"]
    total = report["total"]
    assert (
        total["input_tokens"],
        total["output_tokens"],
        total["cache_creation_tokens"],
        total["cache_read_tokens"],
    ) == (
        111,
        222,
        333,
        444,
    )
    assert total["tool_calls"] == 2
    assert total["wall_seconds"] == 30.0
    assert (
        total["active_seconds"] == 2 + 2 + 1
    )  # 2->4 and 4->6 active, 6->25 waits for the human, 25->26 active: 2 + 2 + 1
    assert report["phases"][0]["output_tokens"] == 222 and report["agents"][0]["agent"] == "main session"
    assert report["not_measured"]


def test_text_report_has_the_phase_agent_and_total_tables_and_ends_with_what_is_not_measured(tmp_path, config_dir):
    project_root, run_id = _closed_run(tmp_path)
    _transcript(SESSION, _typical_entries())

    result = _measure(project_root, run_id)

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert f"Run {run_id}" in lines[0]
    for heading in ("Per phase", "Per agent", "Total", "Not measured"):
        assert any(line.startswith(heading) for line in lines), heading
    row = next(line for line in lines if line.startswith("triage"))
    assert "0:00:30" in row and "0:00:05" in row and "222" in row
    assert lines.index("Not measured") > lines.index("Total")
    assert "1 sessions" not in result.stdout and "Sessions: session-1 (recorded)" in lines
    assert lines[-1].startswith("- ") and "Only transcripts on this machine" in "\n".join(
        lines[lines.index("Not measured") :]
    )


def test_an_unknown_run_exits_one(tmp_path, config_dir):
    project_root, _ = _closed_run(tmp_path)

    result = _measure(project_root, "bugfix-0000")

    assert result.returncode == 1
    assert "no start commit of run bugfix-0000 found in the git history" in result.stderr
    assert "Traceback" not in result.stderr


def test_a_run_id_that_is_not_a_run_id_is_refused_before_anything_is_read(tmp_path, config_dir):
    project_root, _ = _closed_run(tmp_path)

    result = _measure(project_root, "../escape")

    assert result.returncode == 1
    assert "'../escape' is not a valid run id" in result.stderr and "Traceback" not in result.stderr


def test_a_closed_run_whose_files_were_removed_by_cleanup_is_measured_as_before(tmp_path, config_dir):
    project_root, run_id = _closed_run(tmp_path)
    _transcript(SESSION, _typical_entries())
    before = _measure(project_root, run_id, "--json")
    assert before.returncode == 0, before.stderr
    assert run_ccpr(project_root, "cleanup", "--remove").returncode == 0
    assert not (project_root / ".ccpr-state" / "runs" / f"{run_id}.md").exists()

    after = _measure(project_root, run_id, "--json")

    assert after.returncode == 0, after.stderr
    assert json.loads(after.stdout) == json.loads(before.stdout)


def test_an_open_run_is_refused_with_a_clear_message(tmp_path, config_dir):
    project_root = make_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)["run"]

    result = _measure(project_root, run_id)

    assert result.returncode == 1
    assert f"run {run_id} is still open" in result.stderr
    assert result.stdout == ""


def test_a_run_with_no_transcript_at_all_is_an_error_and_not_zeros(tmp_path, config_dir):
    project_root, run_id = _closed_run(tmp_path)

    result = _measure(project_root, run_id, "--json")

    assert result.returncode == 1
    assert f"no transcript found for run {run_id} (sessions known: 1)" in result.stderr
    assert result.stdout == ""


def test_a_missing_transcript_of_one_session_gives_numbers_and_an_incomplete_warning(tmp_path, config_dir):
    project_root, run_id = _closed_run(tmp_path)
    _transcript(SESSION, _typical_entries())
    git_common = project_root / ".git"
    note_dir = git_common / "ccpr" / "run-sessions" / run_id
    (note_dir / "session-gone").write_text("x")

    as_json = json.loads(_measure(project_root, run_id, "--json").stdout)
    as_text = _measure(project_root, run_id).stdout

    assert as_json["complete"] is False
    assert as_json["warnings"] == ["no transcript found for session session-gone (recorded)"]
    assert {"id": "session-gone", "source": "recorded", "found": False} in as_json["sessions"]
    assert as_json["total"]["output_tokens"] == 222
    assert "Incomplete: no transcript found for session session-gone (recorded)" in as_text
    assert "session-gone (recorded, transcript missing)" in as_text


def test_a_phase_without_any_transcript_entry_is_an_incomplete_warning_beside_a_missing_session(tmp_path, config_dir):
    project_root, run_id = _closed_run(tmp_path)
    _transcript(SESSION, [assistant(100, "late")])  # after the run's close commit: cut
    note_dir = project_root / ".git" / "ccpr" / "run-sessions" / run_id
    (note_dir / "session-gone").write_text("x")

    as_json = json.loads(_measure(project_root, run_id, "--json").stdout)
    as_text = _measure(project_root, run_id).stdout

    expected = [
        "no transcript found for session session-gone (recorded)",
        "no transcript entry was found for phase triage: its numbers are missing, not zero",
    ]
    assert as_json["complete"] is False and as_json["warnings"] == expected
    assert as_json["phases"][0]["output_tokens"] == 0
    for warning in expected:
        assert f"Incomplete: {warning}" in as_text


def test_a_run_without_a_session_note_is_found_through_the_ccpr_calls_in_the_transcript(tmp_path, config_dir):
    project_root, run_id = _closed_run(tmp_path, session_id=None)
    folder = re.sub(r"[^A-Za-z0-9]", "-", str(project_root.resolve()))
    entries = [
        assistant(1, "m0", content=[bash("t0", f"ccpr step done investigate --run {run_id}")])
    ] + _typical_entries()
    _transcript("session-old", entries, folder=folder)
    _transcript("session-other", [assistant(2, "mx", content=[bash("t9", "ccpr status")])], folder=folder)

    report = json.loads(_measure(project_root, run_id, "--json").stdout)

    assert report["sessions"] == [{"id": "session-old", "source": "found in transcript", "found": True}]
    assert report["total"]["output_tokens"] == 222 + 2


def test_a_session_whose_only_call_line_holds_a_raw_line_separator_is_still_found_in_the_report(tmp_path, config_dir):
    project_root, run_id = _closed_run(tmp_path)
    folder = re.sub(r"[^A-Za-z0-9]", "-", str(project_root.resolve()))
    _transcript(SESSION, _typical_entries(), folder=folder)
    call = assistant(1, "m1", content=[bash("t1", f"ccpr gate --run {run_id} # a\u2028b")])
    line = json.dumps(call, ensure_ascii=False)
    assert "\u2028" in line
    write_jsonl(_projects() / folder / "session-sep.jsonl", [], tail=line + "\n")

    report = json.loads(_measure(project_root, run_id, "--json").stdout)

    assert report["sessions"] == [
        {"id": SESSION, "source": "recorded", "found": True},
        {"id": "session-sep", "source": "found in transcript", "found": True},
    ]


def test_a_session_both_recorded_and_found_in_the_transcript_is_one_recorded_session_and_one_agent_start(
    tmp_path, config_dir
):
    project_root, run_id = _closed_run(tmp_path)
    folder = re.sub(r"[^A-Za-z0-9]", "-", str(project_root.resolve()))
    call = assistant(1, "m0", content=[bash("t0", f"ccpr gate --run {run_id}")])
    _transcript(SESSION, [call], folder=folder)
    _transcript("aaa-session", [assistant(2, "m1", content=[bash("t1", f"ccpr gate --run {run_id}")])], folder=folder)

    report = json.loads(_measure(project_root, run_id, "--json").stdout)

    assert report["sessions"] == [
        {"id": "aaa-session", "source": "found in transcript", "found": True},
        {"id": SESSION, "source": "recorded", "found": True},
    ]
    assert [(agent["agent"], agent["starts"]) for agent in report["agents"]] == [("main session", 2)]


def test_subagents_of_the_sessions_are_agents_of_the_report(tmp_path, config_dir):
    project_root, run_id = _closed_run(tmp_path)
    main = _transcript(SESSION, _typical_entries())
    subs = main.with_suffix("") / "subagents"
    write_jsonl(subs / "agent-a.jsonl", [assistant(8, "s1", token_usage=usage(5, 6, 7, 8)), assistant(12, "s2")])
    (subs / "agent-a.meta.json").write_text(json.dumps({"agentType": "builder"}))

    report = json.loads(_measure(project_root, run_id, "--json").stdout)

    assert [(agent["agent"], agent["kind"]) for agent in report["agents"]] == [
        ("main session", "main"),
        ("builder", "subagent"),
    ]
    assert report["agents"][1]["output_tokens"] == 6 + 2
    assert report["total"]["output_tokens"] == 222 + 8


def test_names_from_outside_are_sanitised_in_the_text_report(tmp_path, config_dir):
    project_root, run_id = _closed_run(tmp_path)
    main = _transcript(SESSION, _typical_entries())
    subs = main.with_suffix("") / "subagents"
    write_jsonl(subs / "agent-a.jsonl", [assistant(8, "s1")])
    (subs / "agent-a.meta.json").write_text(json.dumps({"agentType": "bad\x1b[2Jname"}))

    result = _measure(project_root, run_id)

    assert result.returncode == 0 and "\x1b" not in result.stdout and "bad\\x1b[2Jname" in result.stdout


def test_a_session_that_only_ran_status_is_not_measured_but_one_that_then_ran_step_done_is(tmp_path, config_dir):
    project_root = make_project(tmp_path)
    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json", env=_env(0, CCPR_SESSION_ID=SESSION))
    run_id = json.loads(started.stdout)["run"]
    looker = run_ccpr(project_root, "status", env=_env(5, CCPR_SESSION_ID="looker-session"))
    assert looker.returncode == 0, looker.stderr
    worker_status = run_ccpr(project_root, "status", env=_env(6, CCPR_SESSION_ID="worker-session"))
    assert worker_status.returncode == 0, worker_status.stderr
    worked = run_ccpr(project_root, "step", "done", "investigate", env=_env(10, CCPR_SESSION_ID="worker-session"))
    assert worked.returncode == 0, worked.stderr
    assert run_ccpr(project_root, "outcome", "not_reproducible", env=_env(20)).returncode == 0
    assert run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass", env=_env(30)).returncode == 0
    for name in (SESSION, "looker-session", "worker-session"):
        _transcript(name, [assistant(12, f"m-{name}", token_usage=usage(1, 1, 1, 1))])

    report = json.loads(_measure(project_root, run_id, "--json").stdout)

    assert [s["id"] for s in report["sessions"]] == [SESSION, "worker-session"]
    assert report["total"]["output_tokens"] == 2


def test_a_transcript_reached_under_two_paths_is_read_once(tmp_path, config_dir):
    project_root, run_id = _closed_run(tmp_path)
    naming_call = assistant(
        8,
        "m-named",
        token_usage=usage(0, 0, 0, 0),
        content=[bash("t-named", f"ccpr step done investigate --run {run_id}")],
    )
    real = _transcript(SESSION, [*_typical_entries(), naming_call], folder="-some-project")
    alias = _projects() / re.sub(r"[^A-Za-z0-9]", "-", str(project_root.resolve()))
    alias.symlink_to(real.parent, target_is_directory=True)
    assert os.path.samefile(real, alias / real.name) and alias != real.parent

    report = json.loads(_measure(project_root, run_id, "--json").stdout)

    assert [agent["starts"] for agent in report["agents"]] == [1]
    assert report["total"]["output_tokens"] == 222


def test_every_session_that_bound_to_the_run_is_measured_as_for_a_sprint_runs_item_sessions(tmp_path, config_dir):
    sessions = ("item-session-1", "item-session-2")
    project_root, run_id = _closed_run(tmp_path, session_id=None, extra_sessions=sessions)
    for number, entries in ((1, [assistant(3, "a1")]), (2, [assistant(5, "b1")])):
        _transcript(f"item-session-{number}", entries)
    assert bindings.recorded_sessions(project_root, run_id) == list(sessions)

    report = json.loads(_measure(project_root, run_id, "--json").stdout)

    assert [s["id"] for s in report["sessions"]] == list(sessions)
    assert report["total"]["output_tokens"] == 4


def test_an_entry_that_cannot_be_counted_exits_one_naming_file_and_version_and_no_content(tmp_path, config_dir):
    project_root, run_id = _closed_run(tmp_path)
    broken = assistant(3, "m2", version="1.2.3", note=CANARY)
    del broken["message"]["usage"]
    path = _transcript(SESSION, [assistant(2, "m1"), broken])

    result = _measure(project_root, run_id)

    assert result.returncode == 1
    assert f"{path}:2:" in result.stderr and "Claude Code 1.2.3" in result.stderr
    assert CANARY not in result.stderr + result.stdout and "Traceback" not in result.stderr


def test_the_report_prints_no_transcript_text(tmp_path, config_dir):
    project_root, run_id = _closed_run(tmp_path)
    entries = [
        assistant(2, "m1", content=[{"type": "text", "text": CANARY}, bash("t1", f"echo {CANARY}")]),
        result_entry(3, "t1"),
        human(5, CANARY),
        assistant(6, "m2", content=[tool_use("t2", "Edit", file_path=CANARY)]),
    ]
    entries[1]["message"]["content"][0]["content"] = CANARY
    _transcript(SESSION, entries)

    result = _measure(project_root, run_id)
    as_json = _measure(project_root, run_id, "--json")

    assert result.returncode == 0 and as_json.returncode == 0
    assert CANARY not in result.stdout + result.stderr + as_json.stdout + as_json.stderr


def _snapshot(root):
    return sorted(
        (str(path.relative_to(root)), path.stat().st_size, path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file()
    )


def test_measuring_writes_nothing_and_commits_nothing(tmp_path, config_dir):
    project_root, run_id = _closed_run(tmp_path)
    _transcript(SESSION, _typical_entries())
    head = subprocess.run(["git", "-C", str(project_root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
    before = _snapshot(project_root) + _snapshot(config_dir)

    for flags in ((), ("--json",)):
        assert _measure(project_root, run_id, *flags).returncode == 0

    assert _snapshot(project_root) + _snapshot(config_dir) == before
    assert (
        subprocess.run(["git", "-C", str(project_root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
        == head
    )
    status = subprocess.run(["git", "-C", str(project_root), "status", "--porcelain"], capture_output=True, text=True)
    assert status.stdout == ""


def test_the_command_is_listed_in_the_help_of_runs(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "runs", "--help")

    assert re.search(r"^\s+measure\s+\S", result.stdout, re.MULTILINE)


def test_a_run_file_that_does_not_load_is_still_an_error_and_not_a_removed_file(tmp_path, config_dir):
    project_root, run_id = _closed_run(tmp_path)
    _transcript(SESSION, _typical_entries())
    (project_root / ".ccpr-state" / "runs" / f"{run_id}.md").write_text("not a run file\n", encoding="utf-8")

    result = _measure(project_root, run_id)

    assert result.returncode == 1
    assert f"{run_id}.md is invalid" in result.stderr
