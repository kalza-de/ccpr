"""Tests for `ccpr.commands.render` -- currently just
`criterion_line()`'s terminal-safety behaviour (IC-58 pentest
MEDIUM-002); every other `render` function is exercised indirectly
through the CLI command tests that call it.
"""

from ccpr.commands import render
from ccpr.engine import flow
from ccpr.engine.gate import CriterionResult


def test_a_run_steps_payload_lists_the_unattended_steps_only_when_there_are_any():
    from ccpr.engine import stepdocs

    action = flow.RunSteps(phase="p", steps=["a", "b"])
    infos = [
        stepdocs.StepInfo(id="a", agent="orchestrator", document="a.md", unattended=True),
        stepdocs.StepInfo(id="b", agent="orchestrator", document="b.md"),
    ]

    with_flag = render.action_to_dict(action, {"a": "orchestrator", "b": "orchestrator"}, infos)
    without = render.action_to_dict(action, {"a": "orchestrator", "b": "orchestrator"}, infos[1:])

    assert with_flag["unattended"] == ["a"]
    assert "unattended" not in without


def test_criterion_line_neutralises_a_hostile_detail():
    # `detail` can carry a work item's title verbatim (see
    # ccpr.engine.gate._format_workitems(), used by several
    # `workitems` criterion checks) -- a hostile title must not reach
    # the terminal unescaped via this, the one place `detail` is
    # printed in human-readable mode (`--json` goes through
    # dataclasses.asdict() instead, never through this function).
    criterion = CriterionResult(
        id="workitems[0]",
        type="workitems",
        status="fail",
        detail="open child items: wi-a1b2c3 (Fix login\x1b]0;pwned\x07 bug)",
    )

    line = render.criterion_line(criterion)

    assert "\x1b" not in line
    assert "\x07" not in line
    assert "\\x1b" in line


def test_criterion_line_prints_a_multiline_workitems_detail_one_line_per_row():
    criterion = CriterionResult(
        id="exit[0]",
        type="workitems",
        status="pass",
        detail="sprint APP Sprint 1: all 2 item(s) finished\n- wi-a [done] First\n- wi-b [wont-do] Second",
    )

    lines = render.criterion_line(criterion).splitlines()

    assert lines[0] == "[pass] exit[0] (workitems): sprint APP Sprint 1: all 2 item(s) finished"
    assert lines[1:] == ["    - wi-a [done] First", "    - wi-b [wont-do] Second"]


def test_criterion_line_still_escapes_control_characters_in_every_row_of_a_workitems_detail():
    criterion = CriterionResult(
        id="exit[0]",
        type="workitems",
        status="fail",
        detail="header\n- wi-a [open] Fix\x1b]0;pwned\x07 bug",
    )

    line = render.criterion_line(criterion)

    assert "\x1b" not in line
    assert "\x07" not in line
    assert len(line.splitlines()) == 2


def test_criterion_line_keeps_other_criterion_types_on_one_line():
    criterion = CriterionResult(id="exit[0]", type="artifact", status="fail", detail="line one\nline two")

    line = render.criterion_line(criterion)

    assert len(line.splitlines()) == 1
    assert "\\x0a" in line


def test_criterion_line_prints_a_command_detail_one_row_per_line_without_an_empty_last_row():
    criterion = CriterionResult(
        id="exit[0]",
        type="command",
        status="fail",
        detail="exit 3\nfull output: /x/exit_0.log\nboom one\nboom two\x1b[2J\n",
    )

    lines = render.criterion_line(criterion).splitlines()

    assert lines[0] == "[fail] exit[0] (command): exit 3"
    assert lines[1:] == ["    full output: /x/exit_0.log", "    boom one", "    boom two\\x1b[2J"]


def test_the_sprint_branch_lines_make_control_characters_in_a_branch_name_visible():
    from ccpr.engine.flow import SprintClose

    closed = render.sprint_close_line(SprintClose(branch="sprint/a\x1b[2Jb", base="main"))
    still_open = render.open_sprint_branches_line("bugfix-1", ["sprint/a\x1b[2Jb"])

    assert "\x1b" not in closed and "sprint/a\\x1b[2Jb" in closed
    assert "\x1b" not in still_open and "sprint/a\\x1b[2Jb" in still_open


def test_the_unchecked_sprint_branches_line_makes_control_characters_visible():
    line = render.unchecked_sprint_branches_line("bugfix-1", "git failed\x1b[2J\nsecond line")

    assert (
        line
        == "could not check the sprint branches for an open copy of run bugfix-1: git failed\\x1b[2J\\x0asecond line"
    )
