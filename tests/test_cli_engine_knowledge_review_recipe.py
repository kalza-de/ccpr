"""End-to-end: walk the real, shipped `knowledge-review` recipe through the real
`python -m ccpr` entry point as a subprocess, on a files-provider project.
"""

import json
from pathlib import Path

import pytest

from _bugfix_recipe_test_helpers import current_phase, make_real_project, write_sections
from _cli_engine_test_helpers import commit_all, run_ccpr, run_step_done

RETRO_SECTIONS = ["What happened", "Went well", "Went wrong", "Instincts", "Proposals"]
REPORT_SECTIONS = ["Summary", "Changes", "Kept", "Not checked", "Constitution", "Reported for later"]
CHECK_STEPS = ["check"]
APPLY_STEPS = ["propose", "apply"]
CONSTITUTION = ".claude/rules/constitution.md"
OTHER_RULE = ".claude/rules/asking.md"

FINDING = """\
---
timestamp: "2026-01-01T00:00:00+00:00"
source:
  agent: dev
kind: bug
severity: low
location: some/file.py:10
summary: a small finding outside the assignment
---
Details go here.
"""


def _ok(project_root, *args):
    result = run_ccpr(project_root, *args)
    assert result.returncode == 0, (args, result.stderr)
    return result


def _gate(project_root, *judgements, manual=False):
    command = "gate-manual" if manual else "gate"
    flags = [arg for j in judgements for arg in ("--judge", j)]
    return run_ccpr(project_root, command, *flags, "--non-interactive", "--json")


def _criteria(gate_result):
    return {c["id"]: c for c in json.loads(gate_result.stdout)["criteria"]}


def _project_with_rules(tmp_path):
    project_root = make_real_project(tmp_path)
    for rel in (CONSTITUTION, OTHER_RULE):
        path = project_root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("- a rule\n", encoding="utf-8")
    commit_all(project_root, "rules")
    return project_root


def _start(project_root):
    started = _ok(project_root, "runs", "start", "knowledge-review", "--json")
    return json.loads(started.stdout)["run"]


def _steps_done(project_root, steps):
    for step in steps:
        assert run_step_done(project_root, step).returncode == 0


def _walk_check(project_root):
    _steps_done(project_root, CHECK_STEPS)
    gate = _gate(project_root)
    assert gate.returncode == 0, gate.stdout
    assert current_phase(project_root) == "knowledge-apply"


def _report_path(run_id):
    return f".ccpr-docs/reviews/{run_id}-knowledge.md"


def _reach_apply_gate(project_root, run_id):
    """The run at the gate of `knowledge-apply`, with a complete report; the caller may change files first."""
    _walk_check(project_root)
    write_sections(project_root, _report_path(run_id), REPORT_SECTIONS)
    _steps_done(project_root, APPLY_STEPS)


def test_knowledge_review_recipe_walks_start_to_close_via_the_cli(tmp_path):
    project_root = _project_with_rules(tmp_path)
    run_id = _start(project_root)
    assert current_phase(project_root) == "knowledge-check"
    _walk_check(project_root)
    write_sections(project_root, _report_path(run_id), REPORT_SECTIONS)
    _steps_done(project_root, APPLY_STEPS)

    gate = _gate(project_root, "exit[2]=pass", manual=True)

    assert gate.returncode == 0, gate.stdout
    assert current_phase(project_root) == "retro"
    write_sections(project_root, f".ccpr-docs/retros/{run_id}-retro-0.md", RETRO_SECTIONS)
    assert run_step_done(project_root, "reflect").returncode == 0
    assert _gate(project_root).returncode == 0
    closing = _gate(project_root)
    assert closing.returncode == 0
    assert (json.loads(closing.stdout)["verdict"], json.loads(closing.stdout)["criteria"]) == ("passed", [])
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []


def test_the_run_binds_no_work_item_has_no_worktree_and_starts_with_an_open_inbox(tmp_path):
    project_root = _project_with_rules(tmp_path)
    incoming = project_root / ".ccpr-state" / "inbox" / "incoming" / "finding.md"
    incoming.parent.mkdir(parents=True)
    incoming.write_text(FINDING, encoding="utf-8")
    commit_all(project_root, "a finding waits")

    run_id = _start(project_root)

    [run_state] = json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"]
    assert (run_state["run"], run_state["recipe"], run_state["work_item"]) == (run_id, "knowledge-review", None)
    assert not run_state.get("worktree")
    assert current_phase(project_root) == "knowledge-check"


def test_knowledge_review_refuses_a_work_item(tmp_path):
    project_root = _project_with_rules(tmp_path)
    item = json.loads(
        _ok(project_root, "item", "add", "--type", "story", "--title", "x", "--priority", "high", "--json").stdout
    )["fields"]["id"]

    result = run_ccpr(project_root, "runs", "start", "knowledge-review", "--work-item", item)

    assert result.returncode == 1
    assert "this recipe does not use work items, but one was given" in result.stderr


def test_the_check_gate_fails_when_the_working_tree_changes_and_passes_when_it_does_not(tmp_path):
    project_root = _project_with_rules(tmp_path)
    _start(project_root)
    _steps_done(project_root, CHECK_STEPS)
    stray = project_root / "stray.txt"
    stray.write_text("changed during the check\n", encoding="utf-8")

    failed = _gate(project_root)

    assert failed.returncode == 1
    assert _criteria(failed)["read-only"]["status"] == "fail"
    assert "stray.txt" in _criteria(failed)["read-only"]["detail"]
    assert current_phase(project_root) == "knowledge-check"

    stray.unlink()
    passed = _gate(project_root)

    assert passed.returncode == 0
    assert _criteria(passed)["read-only"]["status"] == "pass"
    assert current_phase(project_root) == "knowledge-apply"


def test_the_apply_gate_fails_without_the_report_or_with_a_heading_missing_and_passes_with_it(tmp_path):
    project_root = _project_with_rules(tmp_path)
    run_id = _start(project_root)
    _walk_check(project_root)
    write_sections(project_root, _report_path(run_id), REPORT_SECTIONS[:-1])
    _steps_done(project_root, APPLY_STEPS)

    incomplete = _gate(project_root)

    assert _criteria(incomplete)["exit[0]"]["status"] == "fail"
    assert "Reported for later" in _criteria(incomplete)["exit[0]"]["detail"]

    write_sections(project_root, _report_path(run_id), REPORT_SECTIONS)
    complete = _gate(project_root)

    assert _criteria(complete)["exit[0]"]["status"] == "pass"


def test_the_apply_gate_fails_without_the_report_file(tmp_path):
    project_root = _project_with_rules(tmp_path)
    run_id = _start(project_root)
    _walk_check(project_root)
    _steps_done(project_root, APPLY_STEPS)
    (project_root / _report_path(run_id)).unlink()

    missing = _gate(project_root)

    assert _criteria(missing)["exit[0]"]["status"] == "fail"
    assert "file not found" in _criteria(missing)["exit[0]"]["detail"]
    assert current_phase(project_root) == "knowledge-apply"


def test_the_apply_gate_fails_when_the_constitution_changes_and_passes_a_change_to_another_rule_file(tmp_path):
    project_root = _project_with_rules(tmp_path)
    run_id = _start(project_root)
    _reach_apply_gate(project_root, run_id)
    (project_root / OTHER_RULE).write_text("- a rule\n- pruned or added\n", encoding="utf-8")
    (project_root / CONSTITUTION).write_text("- a changed rule\n", encoding="utf-8")

    failed = _gate(project_root)

    unchanged = _criteria(failed)["exit[1]"]
    assert (unchanged["type"], unchanged["status"]) == ("unchanged", "fail")
    assert "constitution.md" in unchanged["detail"]
    assert "asking.md" not in unchanged["detail"]

    (project_root / CONSTITUTION).write_text("- a rule\n", encoding="utf-8")
    passed = _gate(project_root)

    assert _criteria(passed)["exit[1]"]["status"] == "pass"


@pytest.mark.parametrize(
    "rel, text",
    [
        ("ccpr.config.yml", "# a comment that changes the file\n"),
        (".ccpr-custom/recipes/own.md", "an own recipe\n"),
    ],
)
def test_the_apply_gate_fails_when_the_config_or_the_custom_directory_changes(tmp_path, rel, text):
    project_root = _project_with_rules(tmp_path)
    run_id = _start(project_root)
    _reach_apply_gate(project_root, run_id)
    path = project_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(text)

    failed = _gate(project_root)

    unchanged = _criteria(failed)["exit[1]"]
    assert unchanged["status"] == "fail"
    assert rel in unchanged["detail"]


def test_the_apply_gate_passes_in_a_project_without_a_constitution_and_fails_when_one_is_created(tmp_path):
    project_root = make_real_project(tmp_path)
    assert not (project_root / CONSTITUTION).exists()
    run_id = _start(project_root)
    _reach_apply_gate(project_root, run_id)

    absent = _gate(project_root)

    assert _criteria(absent)["exit[1]"]["status"] == "pass"

    (project_root / CONSTITUTION).parent.mkdir(parents=True, exist_ok=True)
    (project_root / CONSTITUTION).write_text("- a new rule\n", encoding="utf-8")
    created = _gate(project_root)

    assert _criteria(created)["exit[1]"]["status"] == "fail"


def test_the_apply_gate_waits_for_the_humans_judgement_and_refuses_a_plain_pass(tmp_path):
    project_root = _project_with_rules(tmp_path)
    run_id = _start(project_root)
    _reach_apply_gate(project_root, run_id)

    pending = _gate(project_root)
    refused = _gate(project_root, "exit[2]=pass")

    assert (_criteria(pending)["exit[2]"]["type"], _criteria(pending)["exit[2]"]["status"]) == ("manual", "pending")
    assert refused.returncode == 2
    assert current_phase(project_root) == "knowledge-apply"

    judged = _gate(project_root, "exit[2]=pass", manual=True)

    assert judged.returncode == 0, judged.stdout
    assert current_phase(project_root) == "retro"


def test_cleanup_keeps_the_report_while_the_run_is_open_and_plans_its_removal_after_the_run_closed(tmp_path):
    project_root = _project_with_rules(tmp_path)
    run_id = _start(project_root)
    _walk_check(project_root)
    write_sections(project_root, _report_path(run_id), REPORT_SECTIONS)
    _steps_done(project_root, APPLY_STEPS)

    open_run = json.loads(_ok(project_root, "cleanup", "--json").stdout)

    assert _report_path(run_id) not in open_run["files"]

    assert _gate(project_root, "exit[2]=pass", manual=True).returncode == 0
    write_sections(project_root, f".ccpr-docs/retros/{run_id}-retro-0.md", RETRO_SECTIONS)
    assert run_step_done(project_root, "reflect").returncode == 0
    assert _gate(project_root).returncode == 0
    assert _gate(project_root).returncode == 0

    closed = json.loads(_ok(project_root, "cleanup", "--json").stdout)

    assert _report_path(run_id) in closed["files"]


def test_the_step_document_path_of_the_check_step_ends_in_the_data_directory_the_package_texts_live_in(tmp_path):
    project_root = _project_with_rules(tmp_path)
    _start(project_root)

    document = json.loads(_ok(project_root, "next", "--json").stdout)["documents"]["check"]

    data_directory = Path(document).parent.parent.parent
    assert document.endswith("phases/knowledge-check/check.md")
    assert data_directory.name == "data"
    assert (data_directory / "phases" / "knowledge-check" / "check.md").is_file()


def test_the_first_line_of_the_help_output_tells_a_command_that_exists_from_one_that_does_not(tmp_path):
    project_root = _project_with_rules(tmp_path)

    known = _ok(project_root, "runs", "--help").stdout
    unknown = _ok(project_root, "nosuchcommand", "--help").stdout

    assert known.splitlines()[0].startswith("usage: ccpr runs")
    assert "abandon" in known
    assert not unknown.splitlines()[0].startswith("usage: ccpr nosuchcommand")
