"""End-to-end: resolve and walk the real, shipped `project-setup`
recipe (IC-29) -- not a fixture copy -- through the real `python -m ccpr`
entry point as a subprocess, mirroring
test_cli_engine_tutor_recipe.py's approach for `tutor`.
"""

from ccpr.paths import data_root
import json

from _cli_engine_test_helpers import (
    DEFAULT_CONFIG,
    SHIPPED_DATA_ROOT,
    ccpr_data_dir,
    git,
    make_project,
    run_ccpr,
    run_step_done,
)


SETUP_STEPS = (
    "detect",
    "ask",
    "write",
    "check",
    "specialize/ask",
    "specialize/facts",
    "specialize/apply",
    "constitution",
    "commit",
)

CONSTITUTION = ".claude/rules/constitution.md"
EMPTY_CONSTITUTION = "# Constitution\n\n## Must\n\n## Should\n"


def _make_real_project(tmp_path, *, config=DEFAULT_CONFIG):
    return make_project(tmp_path, config=config, source_root=SHIPPED_DATA_ROOT)


def _write_constitution(project_root, text=EMPTY_CONSTITUTION):
    path = project_root / CONSTITUTION
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_project_setup_starts_when_a_committed_file_sits_under_an_ignored_directory(tmp_path):
    project_root = _make_real_project(tmp_path)
    (project_root / ".gitignore").write_text("tmp/\n", encoding="utf-8")
    (project_root / "tmp").mkdir()
    (project_root / "tmp" / "kept.txt").write_text("one\n", encoding="utf-8")
    git(project_root, "add", "-f", ".gitignore", "tmp/kept.txt")
    git(project_root, "commit", "-q", "-m", "track a file under an ignored directory")

    started = run_ccpr(project_root, "runs", "start", "project-setup", "--json")

    assert started.returncode == 0, started.stderr
    assert json.loads(started.stdout)["recipe"] == "project-setup"


def test_project_setup_recipe_walks_start_to_close_via_the_cli(tmp_path):
    project_root = _make_real_project(tmp_path)

    started = run_ccpr(project_root, "runs", "start", "project-setup", "--json")
    assert started.returncode == 0, started.stderr
    run_state = json.loads(started.stdout)
    assert run_state["recipe"] == "project-setup"
    assert run_state["phase"] == "setup"

    next_action = run_ccpr(project_root, "next", "--json")
    assert next_action.returncode == 0
    assert json.loads(next_action.stdout) == {
        "run": run_state["run"],
        "type": "run_steps",
        "phase": "setup",
        "steps": ["detect"],
        "agents": {"detect": "orchestrator"},
        "documents": {"detect": str(ccpr_data_dir(project_root) / "phases" / "setup/detect.md")},
        "constraints": {},
    }

    for step_id in SETUP_STEPS:
        step_done = run_step_done(project_root, step_id)
        assert step_done.returncode == 0, step_done.stderr
    _write_constitution(project_root)

    # The phase itself has no exit criteria (`exit: []`) -- the gate
    # passes on the default unchanged check alone and the run moves
    # straight to the recipe's definition of done.
    gate = run_ccpr(project_root, "gate", "--json")
    assert gate.returncode == 0, gate.stderr
    report = json.loads(gate.stdout)
    assert report["scope"] == "phase"
    assert [(c["id"], c["status"]) for c in report["criteria"]] == [("unchanged", "pass")]
    assert report["verdict"] == "passed"

    dod_due = run_ccpr(project_root, "status", "--json")
    assert dod_due.returncode == 0
    assert json.loads(dod_due.stdout)["next_action"]["type"] == "dod_due"

    # dod[0] is the "ccpr.config.yml exists" artifact criterion --
    # machine-checked, already satisfied by the harness-provided config
    # file, so it needs no --judge. dod[1]..dod[4] are the manual criteria
    # (self-test green, human confirmed the summary, setup committed,
    # stack memory blocks confirmed or declined).
    preview = run_ccpr(project_root, "gate", "--non-interactive", "--json")
    assert preview.returncode == 0  # still pending, not failed -- nothing judged yet
    preview_report = json.loads(preview.stdout)
    assert preview_report["verdict"] is None
    statuses = {c["id"]: c["status"] for c in preview_report["criteria"]}
    assert statuses["dod[0]"] == "pass"
    assert statuses["dod[5]"] == "pass"  # the constitution file, empty but with both headings
    assert statuses["dod[1]"] == "pending"
    assert statuses["dod[2]"] == "pending"
    assert statuses["dod[3]"] == "pending"
    assert statuses["dod[4]"] == "pending"

    closed = run_ccpr(
        project_root,
        "gate-manual",
        "--judge",
        "dod[1]=pass",
        "--judge",
        "dod[2]=pass",
        "--judge",
        "dod[3]=pass",
        "--judge",
        "dod[4]=pass",
        "--non-interactive",
        "--json",
    )
    assert closed.returncode == 0, closed.stderr
    assert json.loads(closed.stdout)["verdict"] == "passed"

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []


def test_project_setup_recipe_rejects_a_work_item(tmp_path):
    # project-setup.md declares `work_item: { mode: none }` -- generic
    # engine behaviour, exercised here against the real recipe.
    project_root = _make_real_project(tmp_path)

    result = run_ccpr(project_root, "runs", "start", "project-setup", "--work-item", "SOME-1")

    assert result.returncode == 1
    assert "work item" in (result.stdout + result.stderr).lower()

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []


def test_check_is_followed_by_the_shared_specialize_steps_then_the_constitution_and_the_commit(tmp_path):
    project_root = _make_real_project(tmp_path)
    assert run_ccpr(project_root, "runs", "start", "project-setup").returncode == 0
    for step_id in ("detect", "ask", "write", "check"):
        assert run_step_done(project_root, step_id).returncode == 0

    seen = []
    for step_id in ("specialize/ask", "specialize/facts", "specialize/apply", "constitution", "commit"):
        action = json.loads(run_ccpr(project_root, "status", "--json").stdout)["next_action"]
        seen.append(action["agents"])
        assert run_step_done(project_root, step_id).returncode == 0

    assert seen == [
        {"specialize/ask": "orchestrator"},
        {"specialize/facts": "system-architekt"},
        {"specialize/apply": "orchestrator"},
        {"constitution": "orchestrator"},
        {"commit": "orchestrator"},
    ]


def test_constitution_step_is_the_orchestrators_and_writes_only_the_constitution_file():
    text = (data_root() / "phases" / "setup" / "constitution.md").read_text(encoding="utf-8")

    assert "agent: orchestrator" in text
    assert f"- {CONSTITUTION}" in text  # the declared output


def test_dod_checks_that_the_constitution_file_exists_with_both_headings():
    recipe_text = (data_root() / "recipes" / "project-setup.md").read_text(encoding="utf-8")
    front = recipe_text.split("---")[1]

    assert f"path: {CONSTITUTION}" in front
    assert "- Must" in front and "- Should" in front


def test_dod_fails_without_the_constitution_file(tmp_path):
    project_root = _make_real_project(tmp_path)
    assert run_ccpr(project_root, "runs", "start", "project-setup").returncode == 0
    for step_id in SETUP_STEPS:
        assert run_step_done(project_root, step_id).returncode == 0
    assert run_ccpr(project_root, "gate", "--json").returncode == 0
    git(project_root, "rm", "-q", CONSTITUTION)
    git(project_root, "commit", "-q", "-m", "remove the constitution")

    gate = run_ccpr(project_root, "gate", "--non-interactive", "--json")

    by_id = {c["id"]: c for c in json.loads(gate.stdout)["criteria"]}
    assert by_id["dod[5]"]["status"] == "fail"


def test_step_done_of_a_step_referenced_from_another_phase_commits_its_outputs(tmp_path):
    project_root = _make_real_project(tmp_path)
    assert run_ccpr(project_root, "runs", "start", "project-setup").returncode == 0
    for step_id in ("detect", "ask", "write", "check", "specialize/ask", "specialize/facts"):
        assert run_step_done(project_root, step_id).returncode == 0

    subjects = git(project_root, "log", "--format=%s").splitlines()

    assert any(s.startswith("docs(ccpr):") and "specialize/facts" in s for s in subjects)
    assert git(project_root, "ls-files", ".ccpr-docs/project/stack.md").strip() == ".ccpr-docs/project/stack.md"
