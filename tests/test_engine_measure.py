"""Adding up a run's transcripts per phase and per agent: tokens, tool calls, wall time and active time."""

from ccpr.engine import measure, transcripts
from ccpr.engine.runtimeline import RunTimeline, Segment
from ccpr.engine.transcripts import Source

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

SEC = 1000


def timeline(*segments, start=0, end=100):
    return RunTimeline("run-0000", ms(start), ms(end), [Segment(n, ms(a), ms(b)) for n, a, b in segments])


TWO_PHASES = timeline(("a", 0, 40), ("b", 40, 100))


def _source(tmp_path, name, entries, kind="main", agent=None):
    return Source(write_jsonl(tmp_path / f"{name}.jsonl", entries), kind, agent)


def _compute(run_timeline, *sources):
    return measure.compute(run_timeline, transcripts.read_sources(list(sources)), list(sources))


def _phase(result, name):
    return next(row for row in result.phases if row.name == name)


def _agent(result, name):
    return next(row for row in result.agents if row.name == name)


# --- tokens and tool calls ---------------------------------------------------------------------------------


def test_tokens_and_tool_calls_go_to_the_phase_of_the_messages_own_time(tmp_path):
    entries = [
        assistant(10, "m1", token_usage=usage(1, 2, 3, 4), content=[bash("t1", "ls"), bash("t2", "ls")]),
        assistant(50, "m2", token_usage=usage(10, 20, 30, 40), content=[bash("t3", "ls")]),
    ]

    result = _compute(TWO_PHASES, _source(tmp_path, "s", entries))

    first, second = _phase(result, "a"), _phase(result, "b")
    assert (first.input_tokens, first.output_tokens, first.cache_creation_tokens, first.cache_read_tokens) == (
        1,
        2,
        3,
        4,
    )
    assert first.tool_calls == 2
    assert (second.input_tokens, second.output_tokens, second.cache_creation_tokens, second.cache_read_tokens) == (
        10,
        20,
        30,
        40,
    )
    assert second.tool_calls == 1


def test_a_message_exactly_at_a_boundary_belongs_to_the_phase_that_starts_there(tmp_path):
    result = _compute(TWO_PHASES, _source(tmp_path, "s", [assistant(40, "m1")]))

    assert _phase(result, "a").output_tokens == 0 and _phase(result, "b").output_tokens == 2


def test_messages_at_the_edges_of_the_window_count_and_outside_it_are_cut(tmp_path):
    entries = [assistant(-1, "early"), assistant(0, "first"), assistant(100, "last"), assistant(101, "late")]

    result = _compute(TWO_PHASES, _source(tmp_path, "s", entries))

    assert result.total.output_tokens == 4
    assert _phase(result, "a").output_tokens == 2 and _phase(result, "b").output_tokens == 2


def test_a_phase_entered_twice_is_one_row_with_the_sum(tmp_path):
    entries = [assistant(10, "m1"), assistant(50, "m2"), assistant(90, "m3")]
    run = timeline(("a", 0, 40), ("b", 40, 80), ("a", 80, 100))

    result = _compute(run, _source(tmp_path, "s", entries))

    assert [row.name for row in result.phases] == ["a", "b"]
    assert _phase(result, "a").output_tokens == 4
    assert _phase(result, "a").wall_ms == 60 * SEC


def test_phase_agent_and_total_sums_agree_for_tokens_and_tool_calls(tmp_path):
    main = _source(
        tmp_path,
        "s",
        [assistant(10, "m1", content=[bash("t1", "x")]), assistant(60, "m2", token_usage=usage(7, 8, 9, 10))],
    )
    sub = _source(tmp_path, "a1", [assistant(30, "m3", content=[bash("t2", "x")])], "subagent", "builder")

    result = _compute(TWO_PHASES, main, sub)

    for attribute in ("input_tokens", "output_tokens", "cache_creation_tokens", "cache_read_tokens", "tool_calls"):
        total = getattr(result.total, attribute)
        assert sum(getattr(row, attribute) for row in result.phases) == total
        assert sum(getattr(row, attribute) for row in result.agents) == total
    assert result.total.tool_calls == 2 and result.total.input_tokens == 1 + 7 + 1


# --- agents --------------------------------------------------------------------------------------------------


def test_agents_are_the_main_session_and_the_subagent_types_with_their_starts_summed(tmp_path):
    main = _source(tmp_path, "s", [assistant(10, "m1")])
    first = _source(tmp_path, "a1", [assistant(20, "m2"), assistant(30, "m3")], "subagent", "builder")
    second = _source(tmp_path, "a2", [assistant(50, "m4")], "subagent", "builder")
    other = _source(tmp_path, "a3", [assistant(60, "m5")], "subagent", "reviewer")

    result = _compute(TWO_PHASES, other, second, main, first)

    assert [(row.name, row.kind, row.starts) for row in result.agents] == [
        (measure.MAIN_SESSION, "main", 1),
        ("builder", "subagent", 2),
        ("reviewer", "subagent", 1),
    ]
    assert _agent(result, "builder").output_tokens == 6


def test_a_source_without_entries_in_the_window_is_no_agent_start(tmp_path):
    main = _source(tmp_path, "s", [assistant(10, "m1")])
    elsewhere = _source(tmp_path, "a1", [assistant(500, "m2")], "subagent", "builder")

    result = _compute(TWO_PHASES, main, elsewhere)

    assert [row.name for row in result.agents] == [measure.MAIN_SESSION]


def test_an_agent_rows_active_time_is_its_own_span_without_the_time_between_starts(tmp_path):
    first = _source(tmp_path, "a1", [assistant(10, "m1"), assistant(20, "m2")], "subagent", "builder")
    second = _source(tmp_path, "a2", [assistant(60, "m3"), assistant(65, "m4")], "subagent", "builder")

    result = _compute(TWO_PHASES, first, second)

    assert _agent(result, "builder").active_ms == (10 + 5) * SEC


def test_an_agent_rows_active_time_leaves_out_the_waiting_for_a_human_inside_its_span(tmp_path):
    main = _source(tmp_path, "s", [assistant(10, "m1"), human(30), assistant(31, "m2"), assistant(40, "m3")])

    result = _compute(TWO_PHASES, main)

    assert _agent(result, measure.MAIN_SESSION).active_ms == 10 * SEC


def test_a_subagent_span_is_clipped_to_the_window(tmp_path):
    sub = _source(
        tmp_path,
        "a1",
        [assistant(-50, "m1"), assistant(10, "m2"), assistant(20, "m3"), assistant(300, "m4")],
        "subagent",
        "builder",
    )

    result = _compute(TWO_PHASES, sub)

    assert _agent(result, "builder").active_ms == 10 * SEC


# --- active time ---------------------------------------------------------------------------------------------


def _active(tmp_path, entries, run=TWO_PHASES, extra=()):
    return _compute(run, _source(tmp_path, "s", entries), *extra).total.active_ms


def test_a_gap_ended_by_a_tool_result_or_an_assistant_entry_is_active(tmp_path):
    entries = [assistant(10, "m1", content=[bash("t1", "x")]), result_entry(20, "t1"), assistant(35, "m2")]

    assert _active(tmp_path, entries) == 25 * SEC


def test_a_gap_ended_by_human_input_is_waiting_and_not_active(tmp_path):
    entries = [assistant(10, "m1"), human(70), assistant(72, "m2")]

    assert _active(tmp_path, entries) == 2 * SEC


def test_a_gap_ended_by_the_answer_to_a_question_is_waiting(tmp_path):
    entries = [
        assistant(10, "m1", content=[tool_use("q1", "AskUserQuestion")]),
        result_entry(70, "q1"),
        assistant(71, "m2"),
    ]

    assert _active(tmp_path, entries) == 1 * SEC


def test_a_gap_ended_by_a_task_notification_or_an_agent_message_is_active(tmp_path):
    entries = [
        assistant(10, "m1"),
        user(50, "<task-notification>x</task-notification>", origin={"kind": "task-notification"}),
        user(80, "report", origin={"kind": "peer"}, isMeta=True),
    ]

    assert _active(tmp_path, entries) == 70 * SEC


def test_a_gap_ended_by_a_caveat_before_a_typed_command_is_waiting(tmp_path):
    entries = [
        assistant(10, "m1"),
        user(70, "<local-command-caveat>c</local-command-caveat>", isMeta=True),
        user(70, "<command-name>/clear</command-name>"),
        assistant(72, "m2"),
    ]

    assert _active(tmp_path, entries) == 2 * SEC


def test_a_gap_ended_by_a_compact_summary_before_a_typed_prompt_is_waiting(tmp_path):
    entries = [assistant(10, "m1"), user(70, "summary", isCompactSummary=True), human(70), assistant(72, "m2")]

    assert _active(tmp_path, entries) == 2 * SEC


def test_a_gap_ended_by_a_compact_summary_before_a_task_notification_is_active(tmp_path):
    entries = [
        assistant(10, "m1"),
        user(70, "summary", isCompactSummary=True),
        user(70, "<task-notification>x</task-notification>", origin={"kind": "task-notification"}),
    ]

    assert _active(tmp_path, entries) == 60 * SEC


def test_a_task_notification_that_is_also_meta_still_ends_an_active_gap(tmp_path):
    entries = [
        assistant(10, "m1"),
        user(70, "<task-notification>x</task-notification>", origin={"kind": "task-notification"}, isMeta=True),
    ]

    assert _active(tmp_path, entries) == 60 * SEC


def test_a_gap_ended_by_an_entry_of_a_subagent_file_is_active_even_when_it_opens_with_a_prompt(tmp_path):
    main = _source(tmp_path, "s", [assistant(10, "m1")])
    sub = _source(tmp_path, "a1", [human(60), assistant(65, "m2")], "subagent", "builder")

    assert _compute(TWO_PHASES, main, sub).total.active_ms == 55 * SEC


def test_a_subagent_working_inside_a_gap_makes_it_active_and_is_not_counted_twice(tmp_path):
    main = _source(tmp_path, "s", [assistant(10, "m1"), human(90)])
    sub = _source(
        tmp_path, "a1", [assistant(20, "m2"), assistant(50, "m3"), assistant(80, "m4")], "subagent", "builder"
    )

    result = _compute(TWO_PHASES, main, sub)

    assert result.total.active_ms == 70 * SEC
    assert result.total.active_ms <= result.total.wall_ms


def test_time_before_the_first_and_after_the_last_entry_is_not_counted(tmp_path):
    entries = [assistant(30, "m1"), assistant(40, "m2")]

    assert _active(tmp_path, entries) == 10 * SEC


def test_a_gap_that_starts_before_the_window_counts_from_the_window_start_when_it_is_active(tmp_path):
    entries = [assistant(-100, "m1"), assistant(15, "m2")]

    assert _active(tmp_path, entries) == 15 * SEC


def test_a_gap_that_starts_before_the_window_and_ends_with_human_input_counts_nothing(tmp_path):
    entries = [assistant(-100, "m1"), human(15), assistant(16, "m2")]

    assert _active(tmp_path, entries) == 1 * SEC


def test_a_gap_that_ends_after_the_window_counts_up_to_the_window_end_when_it_is_active(tmp_path):
    entries = [assistant(90, "m1"), assistant(400, "m2")]

    assert _active(tmp_path, entries) == 10 * SEC


def test_a_gap_that_ends_after_the_window_with_human_input_counts_nothing(tmp_path):
    entries = [assistant(90, "m1"), human(400)]

    assert _active(tmp_path, entries) == 0


def test_a_gap_across_a_phase_boundary_is_split_there(tmp_path):
    entries = [assistant(30, "m1"), assistant(55, "m2")]

    result = _compute(TWO_PHASES, _source(tmp_path, "s", entries))

    assert _phase(result, "a").active_ms == 10 * SEC and _phase(result, "b").active_ms == 15 * SEC
    assert result.total.active_ms == 25 * SEC


def test_phase_active_times_add_up_to_the_total_and_never_exceed_wall_time(tmp_path):
    entries = [assistant(5, "m1"), assistant(45, "m2"), human(70), assistant(75, "m3"), assistant(99, "m4")]

    result = _compute(TWO_PHASES, _source(tmp_path, "s", entries))

    assert sum(row.active_ms for row in result.phases) == result.total.active_ms
    assert result.total.active_ms <= result.total.wall_ms
    for row in result.phases:
        assert row.active_ms <= row.wall_ms


def test_wall_time_is_the_window_and_the_phase_windows(tmp_path):
    result = _compute(TWO_PHASES, _source(tmp_path, "s", [assistant(10, "m1")]))

    assert (result.total.wall_ms, _phase(result, "a").wall_ms, _phase(result, "b").wall_ms) == (
        100 * SEC,
        40 * SEC,
        60 * SEC,
    )


# --- the report as data ---------------------------------------------------------------------------------------


def test_the_report_names_what_it_does_not_measure_and_reports_seconds(tmp_path):
    entries = [
        assistant(10, "m1", token_usage=usage(11, 22, 33, 44), content=[bash("t1", "x")]),
        assistant(20, "m2"),
        assistant(40, "m3", token_usage=usage(0, 0, 0, 0)),
    ]
    result = _compute(TWO_PHASES, _source(tmp_path, "s", entries))

    report = result.to_dict()

    assert report["complete"] is True and report["warnings"] == []
    assert {k: v for k, v in report["total"].items() if k.endswith(("tokens", "calls"))} == {
        "input_tokens": 12,
        "output_tokens": 24,
        "cache_read_tokens": 48,
        "cache_creation_tokens": 36,
        "tool_calls": 1,
    }

    assert report["not_measured"] == list(measure.NOT_MEASURED) and len(report["not_measured"]) >= 6
    assert report["total"]["active_seconds"] == 30.0 and report["total"]["wall_seconds"] == 100.0
    assert report["phases"][0]["phase"] == "a" and report["agents"][0]["agent"] == measure.MAIN_SESSION
    assert report["agents"][0]["kind"] == "main" and "wall_seconds" not in report["agents"][0]
    assert report["window"] == {"start": "2030-01-01T10:00:00.000Z", "end": "2030-01-01T10:01:40.000Z"}


# --- phases without data -------------------------------------------------------------------------------------


def _warnings(tmp_path, run_timeline, entries, *extra):
    return _compute(run_timeline, _source(tmp_path, "s", entries), *extra)


def test_a_phase_without_a_counted_message_makes_the_result_incomplete_and_is_named(tmp_path):
    result = _warnings(tmp_path, TWO_PHASES, [assistant(10, "m1"), human(70)])

    assert result.warnings == ["no transcript entry was found for phase b: its numbers are missing, not zero"]
    assert result.complete is False
    assert result.to_dict()["complete"] is False
    assert result.to_dict()["warnings"] == result.warnings


def test_a_message_outside_the_window_does_not_count_for_a_phase(tmp_path):
    result = _warnings(tmp_path, TWO_PHASES, [assistant(-5, "m1"), assistant(50, "m2")])

    assert result.warnings == ["no transcript entry was found for phase a: its numbers are missing, not zero"]


def test_a_message_of_a_subagent_counts_for_its_phase(tmp_path):
    main = _source(tmp_path, "s", [assistant(10, "m1")])
    sub = _source(tmp_path, "a1", [assistant(50, "m2")], "subagent", "builder")

    assert _compute(TWO_PHASES, main, sub).warnings == []


def test_a_phase_with_a_message_in_only_one_of_its_two_stretches_does_not_warn(tmp_path):
    run = timeline(("a", 0, 40), ("b", 40, 80), ("a", 80, 100))

    result = _warnings(tmp_path, run, [assistant(90, "m1"), assistant(50, "m2")])

    assert result.warnings == []


def test_a_phase_entered_twice_without_any_message_warns_once(tmp_path):
    run = timeline(("a", 0, 40), ("b", 40, 80), ("a", 80, 100))

    result = _warnings(tmp_path, run, [assistant(50, "m1")])

    assert result.warnings == ["no transcript entry was found for phase a: its numbers are missing, not zero"]


def test_a_phase_whose_time_window_is_empty_does_not_warn(tmp_path):
    run = timeline(("a", 0, 40), ("b", 40, 40), ("c", 40, 100))

    result = _warnings(tmp_path, run, [assistant(10, "m1"), assistant(50, "m2")])

    assert result.warnings == []


def test_entries_that_lie_outside_the_window_on_one_side_add_no_active_time(tmp_path):
    before = [assistant(-50, "m1"), assistant(-30, "m2")]
    after = [assistant(200, "m3"), assistant(300, "m4")]

    assert _active(tmp_path, before) == 0
    assert _active(tmp_path, after) == 0


def test_a_second_path_to_a_listed_file_is_dropped_and_the_first_spelling_stays(tmp_path):
    real = tmp_path / "real.jsonl"
    real.write_text("{}\n")
    alias = tmp_path / "alias.jsonl"
    alias.symlink_to(real)
    other = tmp_path / "other.jsonl"
    other.write_text("{}\n")

    assert measure._distinct_files([alias, real, other, alias]) == [alias, other]


def test_a_file_that_cannot_be_examined_is_kept_once_per_path(tmp_path):
    missing = tmp_path / "missing.jsonl"
    also_missing = tmp_path / "also-missing.jsonl"

    assert measure._distinct_files([missing, also_missing, missing]) == [missing, also_missing]
