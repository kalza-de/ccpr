"""The SubagentStart context stays within a character budget (Claude Code
persists hook output above 10000 characters to a file and shows the model
only a preview), however long the project's constitution is."""

import copy
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "hooks"))
import test_subagent_start as sub  # noqa: E402

BUDGET = 9000
POINTER_RE = re.compile(r"\((\d+) more Must rules, read \.claude/rules/constitution\.md before you act\)")


def _rule(prefix, number, length=240):
    return f"- {prefix}{number}: " + ("rule %d " % number).ljust(length, "x")


def _constitution(must=60, should=0):
    text = "## Must\n\n" + "\n".join(_rule("C", i) for i in range(1, must + 1)) + "\n"
    if should:
        text += "\n## Should\n\n" + "\n".join(_rule("C", 100 + i) for i in range(1, should + 1)) + "\n"
    return text


def _context(project, payload=None):
    return sub._additional_context(sub._build(project, payload))


def _constitution_must_line(additional):
    (line,) = [line for line in additional.splitlines() if line.startswith("Must: C1:")]
    return line


def _shown_must_numbers(additional):
    return [int(n) for n in re.findall(r"C(\d+): rule", _constitution_must_line(additional))]


def _long_constitution_project(tmp_path, must=60, should=0):
    project = sub._new_project(tmp_path)
    sub._write_constitution(project, _constitution(must, should))
    return project


def test_a_long_constitution_keeps_the_context_within_the_budget(tmp_path):
    project = _long_constitution_project(tmp_path)
    run_state = sub._start_bound_run(project)

    additional = _context(project)

    assert len(additional) <= BUDGET
    lines = additional.splitlines()
    assert all(line in lines for line in sub.ALWAYS_LINES)
    assert f"[ccpr] run {run_state.run}, phase impl-phase." in lines
    assert "Project recipe step draft (debugger), from .ccpr-custom/phases/impl-phase/draft.md:" in lines
    assert sub.context._READ_FIRST_INSTRUCTION in lines


def test_the_cut_must_rules_are_replaced_by_a_pointer_with_count_and_path(tmp_path):
    project = _long_constitution_project(tmp_path)

    additional = _context(project)

    shown = len(_shown_must_numbers(additional))
    (match,) = POINTER_RE.findall(additional)
    assert 0 < shown < 60
    assert shown + int(match) == 60
    assert _constitution_must_line(additional).endswith(
        f"({60 - shown} more Must rules, read .claude/rules/constitution.md before you act)"
    )


def test_the_cut_keeps_the_first_must_rules_in_file_order(tmp_path):
    project = _long_constitution_project(tmp_path)

    additional = _context(project)

    numbers = _shown_must_numbers(additional)
    assert 0 < len(numbers) < 60
    assert numbers == list(range(1, len(numbers) + 1))
    assert f"C{len(numbers) + 1}: rule" not in additional


def test_should_rules_are_cut_before_must_rules(tmp_path):
    project = _long_constitution_project(tmp_path, must=31, should=10)

    additional = _context(project)

    assert len(additional) <= BUDGET
    assert _shown_must_numbers(additional) == list(range(1, 32))
    assert POINTER_RE.search(additional) is None
    (should_line,) = [line for line in additional.splitlines() if line.startswith("Should:")]
    assert should_line == "Should: (10 more -- see .claude/rules/constitution.md)"


def test_a_normal_constitution_is_unchanged_and_has_no_pointer_line(tmp_path):
    project = sub._new_project(tmp_path)
    sub._write_constitution(project)

    additional = _context(project)

    assert "Must rules, read" not in additional
    assert additional.splitlines()[len(sub.ALWAYS_LINES) + 1] == (
        "Must: C1: No personal data leaves the EU. | C2: Every dependency has an OSI-approved licence."
    )


def test_the_several_runs_notice_lists_at_most_ten_run_ids_and_counts_the_rest(tmp_path):
    project = sub._new_project(tmp_path)
    sub._start_bound_run(project)
    for _ in range(14):
        sub._start_second_run(project)
    open_ids = [run_state.run for run_state in sub.runs.list_open(project).runs]

    additional = _context(project)

    (notice,) = sub._several_runs_notice_lines(additional)
    assert notice.startswith(f"[ccpr] several runs are open ({', '.join(open_ids[:10])}) (5 more); ")
    assert open_ids[10] not in notice


def test_the_budget_holds_with_many_open_runs_with_long_ids(tmp_path, monkeypatch):
    project = _long_constitution_project(tmp_path)
    sub._start_bound_run(project)
    sub._start_second_run(project)
    real = sub.runs.list_open(project)
    real.runs = [copy.copy(real.runs[0]) for _ in range(200)]
    for number, run_state in enumerate(real.runs):
        run_state.run = f"change-{number:04d}-" + "a" * 50
    monkeypatch.setattr(sub.runs, "list_open", lambda root: real)

    additional = _context(project)

    assert len(additional) <= BUDGET
    assert "(190 more)" in additional
    assert POINTER_RE.search(additional)


def test_with_no_room_left_only_the_pointer_lines_of_the_constitution_remain(tmp_path):
    project = _long_constitution_project(tmp_path, must=60, should=12)

    lines = sub.context._constitution_lines(project, 0)

    assert lines == [
        "Project constitution (.claude/rules/constitution.md), binding for your work; a Must rule is never broken:",
        "Must: (60 more Must rules, read .claude/rules/constitution.md before you act)",
        "Should: (12 more -- see .claude/rules/constitution.md)",
    ]


def test_hook_command_applies_the_budget_end_to_end(tmp_path):
    project = _long_constitution_project(tmp_path)
    sub._start_bound_run(project)

    result = sub._run_hook(project, json.dumps(sub._payload()))

    assert result.returncode == 0, result.stderr
    additional = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert len(additional) <= BUDGET
    assert POINTER_RE.search(additional)


def _joined_length(lines):
    return sub.context._joined_length(lines)


def test_a_long_constitution_with_skipped_lines_keeps_the_note_within_the_budget(tmp_path):
    clean = _long_constitution_project(tmp_path / "clean", must=60)
    dirty = sub._new_project(tmp_path / "dirty")
    malformed = "\n".join(f"- rule without an id {number}" for number in range(40))
    sub._write_constitution(dirty, _constitution(must=60) + malformed + "\n")
    room = _joined_length(sub.context._constitution_lines(clean, 3000))

    lines = sub.context._constitution_lines(dirty, room)

    numbers = ", ".join(str(number) for number in range(63, 103))
    note = (
        f"Note: .claude/rules/constitution.md lines {numbers} are not of the form "
        "`- C<n>: <sentence>` and were skipped."
    )
    assert lines[-1] == note
    assert _joined_length(lines) <= room
    assert len(_shown_must_numbers("\n".join(lines))) > 0


def test_the_constitution_header_counts_against_the_room_of_the_rules(tmp_path):
    project = _long_constitution_project(tmp_path, must=60)
    rules, _ = sub.context._scan_constitution(project)
    header = "Project constitution (.claude/rules/constitution.md), binding for your work; a Must rule is never broken:"
    one_more = sub.context._constitution_body(rules, 11, 0)
    room = _joined_length([header, *one_more]) - 1

    lines = sub.context._constitution_lines(project, room)

    assert lines[0] == header
    assert _joined_length(lines) <= room
    assert len(_shown_must_numbers("\n".join(lines))) == 10


def _should_numbers(lines):
    (should_line,) = [line for line in lines if line.startswith("Should:")]
    return [int(n) for n in re.findall(r"C(\d+): rule", should_line)], should_line


def test_a_room_for_all_must_and_some_should_rules_cuts_the_should_rules_from_the_end(tmp_path):
    project = _long_constitution_project(tmp_path, must=5, should=8)
    rules, _ = sub.context._scan_constitution(project)
    header = "Project constitution (.claude/rules/constitution.md), binding for your work; a Must rule is never broken:"
    room = _joined_length([header, *sub.context._constitution_body(rules, 5, 3)])

    lines = sub.context._constitution_lines(project, room)

    assert _joined_length(lines) <= room
    assert _shown_must_numbers("\n".join(lines)) == [1, 2, 3, 4, 5]
    assert POINTER_RE.search("\n".join(lines)) is None
    numbers, should_line = _should_numbers(lines)
    assert numbers == [101, 102, 103]
    assert should_line.endswith("(5 more -- see .claude/rules/constitution.md)")


def test_a_constitution_with_only_must_rules_has_no_should_line(tmp_path):
    project = _long_constitution_project(tmp_path, must=3, should=0)

    lines = sub.context._constitution_lines(project, 9000)

    assert [line for line in lines if line.startswith("Should:")] == []
    assert len(_shown_must_numbers("\n".join(lines))) == 3


def test_a_constitution_with_only_should_rules_has_no_must_line(tmp_path):
    project = sub._new_project(tmp_path)
    sub._write_constitution(project, "## Should\n\n" + "\n".join(_rule("C", i) for i in range(1, 4)) + "\n")

    lines = sub.context._constitution_lines(project, 9000)

    assert [line for line in lines if line.startswith("Must:")] == []
    numbers, _ = _should_numbers(lines)
    assert numbers == [1, 2, 3]


def test_the_room_counts_each_line_with_its_separator_in_characters(tmp_path):
    assert sub.context._joined_length(["ab", "c", ""]) == 3 + 2 + 1
    project = _long_constitution_project(tmp_path, must=60)
    rules, _ = sub.context._scan_constitution(project)
    header = "Project constitution (.claude/rules/constitution.md), binding for your work; a Must rule is never broken:"
    eleven = [header, *sub.context._constitution_body(rules, 11, 0)]
    room = len("\n".join(["previous line", *eleven])) - len("previous line")

    assert len(_shown_must_numbers("\n".join(sub.context._constitution_lines(project, room)))) == 11
    assert len(_shown_must_numbers("\n".join(sub.context._constitution_lines(project, room - 1)))) == 10


def test_the_whole_output_fits_the_budget_to_the_character(tmp_path, monkeypatch):
    project = _long_constitution_project(tmp_path, must=60)
    sub._start_bound_run(project)
    monkeypatch.setattr(sub.context, "SUBAGENT_START_BUDGET", 9000)
    base = _context(project)
    cut = len(_shown_must_numbers(base))
    rules, _ = sub.context._scan_constitution(project)
    pointer_line_one_more = sub.context._constitution_body(rules, cut + 1, 0)[0]
    exact = len(base) - len(_constitution_must_line(base)) + len(pointer_line_one_more)

    monkeypatch.setattr(sub.context, "SUBAGENT_START_BUDGET", exact)
    assert len(_shown_must_numbers(_context(project))) == cut + 1
    monkeypatch.setattr(sub.context, "SUBAGENT_START_BUDGET", exact - 1)
    assert len(_shown_must_numbers(_context(project))) == cut


def _notice_for(tmp_path, extra_runs):
    project = sub._new_project(tmp_path)
    sub._start_bound_run(project)
    for _ in range(extra_runs):
        sub._start_second_run(project)
    (notice,) = sub._several_runs_notice_lines(_context(project))
    return notice


def test_exactly_ten_open_runs_are_listed_without_a_more_count(tmp_path):
    notice = _notice_for(tmp_path, 9)

    assert ") (" not in notice.split(";")[0]
    assert "more)" not in notice


def test_eleven_open_runs_list_ten_and_count_one_more(tmp_path):
    assert ") (1 more); " in _notice_for(tmp_path, 10)
