"""With `--json`, a refusal, an error or "nothing to do" prints one line on
stderr and no JSON on stdout; the exit code says which. `gate` is the
exception once a gate is due: it prints its report on stdout while criteria
are pending (also with the still-pending refusal, exit 2, which adds one
error line on stderr) and when the verdict is `failed` (exit 1). The handbook
states this in its general part, and these tests pin the behaviour (through
the CLI) and each claim of the handbook paragraph.
"""

import json
import re
from pathlib import Path

from _bugfix_recipe_test_helpers import make_real_project, reach_dod_due, reach_fix_phase
from _cli_engine_test_helpers import make_project, run_ccpr

COMMANDS_HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"
PARAGRAPH_START = "With `--json`, a refusal"


def _assert_one_stderr_line_and_no_stdout(result, *, exit_code, starts_with):
    assert result.returncode == exit_code, (result.stdout, result.stderr)
    assert result.stdout == ""
    lines = [line for line in result.stderr.splitlines() if line.strip()]
    assert len(lines) == 1, result.stderr
    assert lines[0].startswith(starts_with), lines[0]


def test_status_json_without_an_open_run_prints_one_stderr_line_and_exits_3(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "status", "--json")

    _assert_one_stderr_line_and_no_stdout(result, exit_code=3, starts_with="ccpr status: no open run")


def test_gate_json_without_an_open_run_prints_one_stderr_line_and_exits_3(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "gate", "--json")

    _assert_one_stderr_line_and_no_stdout(result, exit_code=3, starts_with="ccpr gate: no open run")


def test_gate_json_with_a_gate_not_due_prints_one_error_line_and_exits_1(tmp_path):
    project_root = make_project(tmp_path)
    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json")
    assert json.loads(started.stdout)["status"] == "open"

    result = run_ccpr(project_root, "gate", "--json")

    _assert_one_stderr_line_and_no_stdout(result, exit_code=1, starts_with="ccpr gate: error: ")


def test_status_json_without_an_open_run_keeps_one_stderr_line_when_a_run_file_does_not_load(tmp_path):
    project_root = make_project(tmp_path)
    runs_dir = project_root / ".ccpr-state" / "runs"
    runs_dir.mkdir(parents=True)
    (runs_dir / "broken-run.md").write_text("no front matter here\n", encoding="utf-8")

    result = run_ccpr(project_root, "status", "--json")

    _assert_one_stderr_line_and_no_stdout(result, exit_code=3, starts_with="ccpr status: no open run")
    assert "broken-run.md" in result.stderr


def _project_at_dod_gate(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)["run"]
    reach_fix_phase(project_root, run_id)
    reach_dod_due(project_root, run_id)
    return project_root


def test_gate_json_judge_with_criteria_still_pending_prints_the_report_then_one_error_line_and_exits_2(tmp_path):
    project_root = _project_at_dod_gate(tmp_path)

    result = run_ccpr(project_root, "gate", "--json", "--judge", "dod[0]=pass", "--non-interactive")

    assert result.returncode == 2, (result.stdout, result.stderr)
    assert json.loads(result.stdout)["verdict"] is None
    lines = [line for line in result.stderr.splitlines() if line.strip()]
    assert len(lines) == 1, result.stderr
    assert lines[0].startswith("ccpr gate: error: still pending"), lines[0]


def test_gate_json_judge_for_a_criterion_that_is_not_pending_prints_one_error_line_and_no_json(tmp_path):
    project_root = _project_at_dod_gate(tmp_path)

    result = run_ccpr(project_root, "gate", "--json", "--judge", "dod[1]=pass", "--non-interactive")

    _assert_one_stderr_line_and_no_stdout(result, exit_code=2, starts_with="ccpr gate: error: --judge for dod[1]")


def _json_flag_paragraph() -> str:
    text = COMMANDS_HANDBOOK.read_text(encoding="utf-8")
    start = text.find(PARAGRAPH_START)
    assert start != -1, f"paragraph starting {PARAGRAPH_START!r} not found"
    end = re.search(r"\n\s*\n", text[start:])
    paragraph = text[start : start + end.start()] if end else text[start:]
    return " ".join(paragraph.split())


def test_handbook_says_json_refusals_print_one_stderr_line_and_no_json():
    paragraph = _json_flag_paragraph()

    assert "a refusal, an error or \"nothing to do\" prints one line on stderr" in paragraph
    assert "no JSON on stdout" in paragraph
    assert "for example `status` without an open run" in paragraph


def test_handbook_names_gate_as_the_exception_that_prints_its_report():
    paragraph = _json_flag_paragraph()

    assert "`gate` is the exception once a gate is due" in paragraph
    assert "its report on stdout while criteria are pending" in paragraph


def test_handbook_says_the_still_pending_refusal_exits_2_with_the_report_and_one_error_line():
    paragraph = _json_flag_paragraph()

    assert "With `--judge` and criteria still pending it refuses with exit `2`" in paragraph
    assert "the report on stdout, then one error line on stderr" in paragraph


def test_handbook_says_a_failed_gate_verdict_prints_the_report_and_exits_1():
    paragraph = _json_flag_paragraph()

    assert "when a recorded verdict is `failed` (exit `1`)" in paragraph


def test_handbook_says_the_exit_code_tells_the_cases_apart_and_links_the_table():
    paragraph = _json_flag_paragraph()

    assert "The exit code says which case it was, see [exit codes](#exit-codes)." in paragraph


def test_handbook_names_the_exit_codes_of_its_two_examples():
    paragraph = _json_flag_paragraph()

    assert "`status` without an open run (exit `3`)" in paragraph
    assert "`gate` when no gate is due (exit `1`)" in paragraph


def test_handbook_has_the_exit_codes_heading_the_paragraph_links_to():
    text = COMMANDS_HANDBOOK.read_text(encoding="utf-8")

    assert re.search(r"^### Exit codes$", text, re.MULTILINE)
