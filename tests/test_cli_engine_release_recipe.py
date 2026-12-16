"""End-to-end: walk the real, shipped `release` recipe through the real
`python -m ccpr` entry point as a subprocess, on a files-provider project with
a milestone `v1`.
"""

import json

from _bugfix_recipe_test_helpers import current_phase, make_real_project, write_sections
from _cleanup_test_helpers import entry_path, entry_text, run_file_text, run_path, write
from _cli_engine_test_helpers import commit_all, run_ccpr, run_step_done

NOTES_SECTIONS = ["Changes", "Upgrade Notes", "Known Issues"]
PREPARE_SECTIONS = ["Config and Secrets", "Data Changes", "Rollback Plan", "Version Tag and CI", "Security Check"]
DEPLOY_SECTIONS = ["Staging", "Production", "Status", "Second Opinion"]
DEPLOY_STEPS = ["deploy-staging", "go-ahead", "deploy-production", "second-opinion"]
CLOSE_SECTIONS = ["Monitoring", "Runbook"]
RETRO_SECTIONS = ["What happened", "Went well", "Went wrong", "Instincts", "Proposals"]


def _ok(project_root, *args):
    result = run_ccpr(project_root, *args)
    assert result.returncode == 0, (args, result.stderr)
    return result


def _add_item(project_root, title):
    result = _ok(
        project_root,
        "item",
        "add",
        "--type",
        "story",
        "--title",
        title,
        "--priority",
        "high",
        "--milestone",
        "v1",
        "--json",
    )
    return json.loads(result.stdout)["fields"]["id"]


def _gate(project_root, *judgements, manual=False):
    command = "gate-manual" if manual else "gate"
    flags = [arg for j in judgements for arg in ("--judge", j)]
    return run_ccpr(project_root, command, *flags, "--non-interactive", "--json")


def _criteria(gate_result):
    return {c["id"]: c for c in json.loads(gate_result.stdout)["criteria"]}


def _start_release(project_root):
    _ok(project_root, "milestone", "add", "v1")
    open_item = _add_item(project_root, "Export to CSV")
    started = _ok(project_root, "runs", "start", "release", "--milestone", "v1", "--json")
    return json.loads(started.stdout)["run"], open_item


def _prepare_documents(project_root, run_id):
    write_sections(project_root, f".ccpr-docs/releases/{run_id}-release-notes.md", NOTES_SECTIONS)
    write_sections(project_root, f".ccpr-docs/releases/{run_id}-prepare.md", PREPARE_SECTIONS)
    for step in ("notes", "checklist", "security-check"):
        assert run_step_done(project_root, step).returncode == 0


def _walk_prepare(project_root, run_id, open_item):
    _prepare_documents(project_root, run_id)
    _ok(project_root, "item", "set", open_item, "--state", "done")
    gate = _gate(project_root, "exit[3]=pass")
    assert gate.returncode == 0, gate.stdout
    assert current_phase(project_root) == "release-deploy"


def _deploy_documents(project_root, run_id, sections=DEPLOY_SECTIONS, steps=DEPLOY_STEPS):
    write_sections(project_root, f".ccpr-docs/releases/{run_id}-deploy.md", sections)
    for step in steps:
        assert run_step_done(project_root, step).returncode == 0


def _walk_deploy(project_root, run_id):
    _deploy_documents(project_root, run_id)
    gate = _gate(project_root, "exit[1]=pass", "exit[2]=pass", manual=True)
    assert gate.returncode == 0, gate.stdout
    assert current_phase(project_root) == "release-close"


def _close_documents(project_root, run_id):
    write_sections(project_root, f".ccpr-docs/releases/{run_id}-close.md", CLOSE_SECTIONS)
    for step in ("monitoring", "mark-released", "cleanup"):
        assert run_step_done(project_root, step).returncode == 0


def _walk_close(project_root, run_id):
    _close_documents(project_root, run_id)
    _ok(project_root, "milestone", "release", "v1")
    gate = _gate(project_root)
    assert gate.returncode == 0, gate.stdout
    assert current_phase(project_root) == "retro"


def test_release_start_is_refused_without_a_milestone_and_for_an_unknown_one_and_writes_no_run(tmp_path):
    project_root = make_real_project(tmp_path)
    _ok(project_root, "milestone", "add", "v1")

    without = run_ccpr(project_root, "runs", "start", "release")
    unknown = run_ccpr(project_root, "runs", "start", "release", "--milestone", "v2")

    assert without.returncode == 1
    assert "requires a milestone" in without.stderr
    assert unknown.returncode == 1
    assert "v2" in unknown.stderr
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []


def test_release_start_is_refused_for_a_work_item(tmp_path):
    project_root = make_real_project(tmp_path)
    _ok(project_root, "milestone", "add", "v1")
    item = _add_item(project_root, "Export to CSV")

    result = run_ccpr(project_root, "runs", "start", "release", "--milestone", "v1", "--work-item", item)

    assert result.returncode == 1
    assert "this recipe does not use work items, but one was given" in result.stderr
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []


def test_release_run_binds_to_the_milestone_and_starts_in_release_prepare(tmp_path):
    project_root = make_real_project(tmp_path)

    run_id, _ = _start_release(project_root)

    [run_state] = json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"]
    assert (run_state["run"], run_state["recipe"], run_state["milestone"]) == (run_id, "release", "v1")
    assert run_state["work_item"] is None
    assert current_phase(project_root) == "release-prepare"


def test_release_prepare_gate_fails_while_an_item_of_the_milestone_is_open_and_passes_once_it_is_done(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id, open_item = _start_release(project_root)
    _prepare_documents(project_root, run_id)

    blocked = _gate(project_root, "exit[3]=pass")

    assert blocked.returncode == 1
    first = _criteria(blocked)["exit[0]"]
    assert (first["type"], first["status"]) == ("workitems", "fail")
    assert first["detail"].startswith("milestone 'v1': still open: ")
    assert open_item in first["detail"] and "Export to CSV" in first["detail"]
    assert current_phase(project_root) == "release-prepare"

    _ok(project_root, "item", "set", open_item, "--state", "done")
    passed = _gate(project_root, "exit[3]=pass")

    assert passed.returncode == 0
    assert _criteria(passed)["exit[0]"]["detail"] == "milestone 'v1': no open items"
    assert current_phase(project_root) == "release-deploy"


def test_release_prepare_gate_asks_a_judge_for_the_security_review(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id, open_item = _start_release(project_root)
    _prepare_documents(project_root, run_id)
    _ok(project_root, "item", "set", open_item, "--state", "done")

    pending = _gate(project_root)

    criteria = _criteria(pending)
    assert [criteria[f"exit[{i}]"]["status"] for i in range(3)] == ["pass", "pass", "pass"]
    assert (criteria["exit[3]"]["status"], criteria["exit[3]"]["judge"]) == ("pending", "security-master")


def test_release_prepare_gate_fails_when_the_prepare_checklist_lacks_a_section(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id, open_item = _start_release(project_root)
    _prepare_documents(project_root, run_id)
    write_sections(project_root, f".ccpr-docs/releases/{run_id}-prepare.md", PREPARE_SECTIONS[:-1])
    _ok(project_root, "item", "set", open_item, "--state", "done")

    gate = _gate(project_root, "exit[3]=pass")

    assert gate.returncode == 1
    assert _criteria(gate)["exit[2]"]["status"] == "fail"
    assert "Security Check" in _criteria(gate)["exit[2]"]["detail"]


def test_release_deploy_gate_needs_the_humans_go_live_through_gate_manual(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id, open_item = _start_release(project_root)
    _walk_prepare(project_root, run_id, open_item)
    _deploy_documents(project_root, run_id)

    pending = _gate(project_root)
    refused = _gate(project_root, "exit[1]=pass", "exit[2]=pass")

    criteria = _criteria(pending)
    assert (criteria["exit[1]"]["status"], criteria["exit[1]"]["judge"]) == ("pending", "qa-tester")
    assert (criteria["exit[2]"]["type"], criteria["exit[2]"]["status"]) == ("manual", "pending")
    assert refused.returncode == 2
    assert current_phase(project_root) == "release-deploy"

    passed = _gate(project_root, "exit[1]=pass", "exit[2]=pass", manual=True)

    assert passed.returncode == 0
    assert current_phase(project_root) == "release-close"


def test_release_deploy_gate_is_not_due_while_the_go_ahead_step_is_open(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id, open_item = _start_release(project_root)
    _walk_prepare(project_root, run_id, open_item)
    _deploy_documents(project_root, run_id, steps=["deploy-staging"])

    gate = _gate(project_root, "exit[1]=pass", "exit[2]=pass", manual=True)

    assert gate.returncode == 1
    assert "next action is RunSteps" in gate.stderr
    assert current_phase(project_root) == "release-deploy"


def test_release_deploy_gate_fails_when_production_was_never_deployed(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id, open_item = _start_release(project_root)
    _walk_prepare(project_root, run_id, open_item)
    _deploy_documents(project_root, run_id, sections=["Staging", "Status", "Second Opinion"])

    gate = _gate(project_root, "exit[1]=pass", "exit[2]=pass", manual=True)

    assert gate.returncode == 1
    first = _criteria(gate)["exit[0]"]
    assert first["status"] == "fail"
    assert "Production" in first["detail"]
    assert current_phase(project_root) == "release-deploy"


def test_release_deploy_that_failed_goes_through_the_ordinary_gate_and_opens_a_decision_after_three_attempts(
    tmp_path,
):
    project_root = make_real_project(tmp_path)
    run_id, open_item = _start_release(project_root)
    _walk_prepare(project_root, run_id, open_item)
    _deploy_documents(project_root, run_id)

    for _ in range(3):
        failed = _gate(project_root, "exit[1]=fail:smoke test red, rolled back", "exit[2]=pass", manual=True)
        assert failed.returncode == 1

    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    assert status["next_action"]["type"] == "decision_pending"
    assert status["phase"] == "release-deploy"
    assert status["next_action"]["decision"]["options"] == ["retry", "pass-with-conditions", "abort"]


def test_release_close_gate_fails_until_the_milestone_is_released(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id, open_item = _start_release(project_root)
    _walk_prepare(project_root, run_id, open_item)
    _walk_deploy(project_root, run_id)
    _close_documents(project_root, run_id)

    before = _gate(project_root)

    assert before.returncode == 1
    released_check = _criteria(before)["exit[1]"]
    assert (released_check["status"], released_check["detail"]) == ("fail", "milestone 'v1': not released yet")
    assert current_phase(project_root) == "release-close"

    _ok(project_root, "milestone", "release", "v1")
    after = _gate(project_root)

    assert after.returncode == 0
    assert _criteria(after)["exit[1]"]["detail"] == "milestone 'v1': released"
    assert current_phase(project_root) == "retro"


def test_release_close_gate_counts_every_early_gate_and_the_third_opens_a_decision(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id, open_item = _start_release(project_root)
    _walk_prepare(project_root, run_id, open_item)
    _walk_deploy(project_root, run_id)
    _close_documents(project_root, run_id)

    attempts = [_gate(project_root).returncode for _ in range(3)]

    assert attempts == [1, 1, 1]
    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    assert status["next_action"]["type"] == "decision_pending"
    assert status["phase"] == "release-close"


def test_release_recipe_walks_start_to_close_via_the_cli(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id, open_item = _start_release(project_root)
    _walk_prepare(project_root, run_id, open_item)
    _walk_deploy(project_root, run_id)
    _walk_close(project_root, run_id)

    write_sections(project_root, f".ccpr-docs/retros/{run_id}-retro-0.md", RETRO_SECTIONS)
    assert run_step_done(project_root, "reflect").returncode == 0
    assert _gate(project_root).returncode == 0

    assert json.loads(run_ccpr(project_root, "status", "--json").stdout)["next_action"]["type"] == "dod_due"
    closing = _gate(project_root)

    assert closing.returncode == 0
    report = json.loads(closing.stdout)
    assert (report["verdict"], report["criteria"]) == ("passed", [])
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []
    milestones = json.loads(run_ccpr(project_root, "milestone", "list", "--json").stdout)
    assert [(m["name"], m["released"]) for m in milestones] == [("v1", True)]


def _add_closed_run_files(project_root, run_id="change-aaaa"):
    older = {
        run_path(run_id): run_file_text(run_id, "closed"),
        f".ccpr-docs/reviews/{run_id}-review.md": "an older review\n",
        entry_path("0123456789abcdef"): entry_text("0123456789abcdef", "rejected"),
    }
    for rel, text in older.items():
        write(project_root, rel, text)
    commit_all(project_root, "an older closed run")
    return list(older)


def test_release_cleanup_step_removes_the_files_of_an_older_closed_run_and_the_close_gate_and_dod_pass_after_it(
    tmp_path,
):
    project_root = make_real_project(tmp_path)
    older_files = _add_closed_run_files(project_root)
    run_id, open_item = _start_release(project_root)
    _walk_prepare(project_root, run_id, open_item)
    _walk_deploy(project_root, run_id)
    write_sections(project_root, f".ccpr-docs/releases/{run_id}-close.md", CLOSE_SECTIONS)
    for step in ("monitoring", "mark-released"):
        assert run_step_done(project_root, step).returncode == 0
    _ok(project_root, "milestone", "release", "v1")
    commit_all(project_root, "release documents")

    cleaned = _ok(project_root, "cleanup", "--remove", "--json")
    assert run_step_done(project_root, "cleanup").returncode == 0

    report = json.loads(cleaned.stdout)
    assert report["removed"] is True
    assert sorted(report["files"]) == sorted(older_files)
    assert report["open_runs"] == [run_id]
    for rel in older_files:
        assert not (project_root / rel).exists()
    assert (project_root / f".ccpr-state/runs/{run_id}.md").exists()
    assert (project_root / f".ccpr-docs/releases/{run_id}-close.md").exists()
    gate = _gate(project_root)
    assert gate.returncode == 0, gate.stdout
    assert current_phase(project_root) == "retro"

    write_sections(project_root, f".ccpr-docs/retros/{run_id}-retro-0.md", RETRO_SECTIONS)
    assert run_step_done(project_root, "reflect").returncode == 0
    assert _gate(project_root).returncode == 0
    closing = _gate(project_root)
    assert (closing.returncode, json.loads(closing.stdout)["verdict"]) == (0, "passed")
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []


def test_release_cleanup_step_is_the_last_step_of_the_close_phase_and_the_gate_waits_for_it(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id, open_item = _start_release(project_root)
    _walk_prepare(project_root, run_id, open_item)
    _walk_deploy(project_root, run_id)
    write_sections(project_root, f".ccpr-docs/releases/{run_id}-close.md", CLOSE_SECTIONS)
    for step in ("monitoring", "mark-released"):
        assert run_step_done(project_root, step).returncode == 0
    _ok(project_root, "milestone", "release", "v1")

    gate = _gate(project_root)

    assert gate.returncode == 1
    assert "next action is RunSteps" in gate.stderr
    assert current_phase(project_root) == "release-close"
