"""End-to-end: resolve and walk the real, shipped `project-setup`
recipe (IC-29) -- not a fixture copy -- through the real `python -m ccpr`
entry point as a subprocess, mirroring
test_cli_engine_tutor_recipe.py's approach for `tutor`.
"""

from ccpr.paths import data_root
import json
import re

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


def test_commit_step_names_every_tracked_setup_path_and_uses_only_explicit_paths():
    step_text = (data_root() / "phases" / "setup" / "commit.md").read_text(encoding="utf-8")

    for path in (
        "ccpr.config.yml",
        ".claude/settings.json",
        ".gitignore",
        ".ccpr-custom",
        ".ccpr-state",
    ):
        assert path in step_text
    assert "git status --short" in step_text
    assert "git add -A" not in re.sub(r"never[^.]*git add -A", "", step_text)
    # The Bash guard denies any command naming `.ccpr-state`, so no
    # runnable `git add`/`git commit` line may name it.
    for line in step_text.splitlines():
        if line.lstrip().startswith("git add") or line.lstrip().startswith("git commit"):
            assert ".ccpr-state" not in line


def test_recipe_dod_asks_the_human_to_confirm_the_setup_is_committed():
    recipe_text = (data_root() / "recipes" / "project-setup.md").read_text(encoding="utf-8")

    assert "git status --short" in recipe_text
    assert "committed" in recipe_text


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


def test_commit_step_names_agent_memory_as_a_setup_path_when_present():
    step_text = (data_root() / "phases" / "setup" / "commit.md").read_text(encoding="utf-8")

    assert ".claude/agent-memory" in step_text


def _constitution_step_text():
    return " ".join((data_root() / "phases" / "setup" / "constitution.md").read_text(encoding="utf-8").split())


def test_constitution_step_is_the_orchestrators_and_writes_only_the_constitution_file():
    text = (data_root() / "phases" / "setup" / "constitution.md").read_text(encoding="utf-8")

    assert "agent: orchestrator" in text
    assert f"- {CONSTITUTION}" in text  # the declared output


def test_constitution_step_confirms_rule_by_rule_from_the_derived_candidates():
    text = _constitution_step_text()

    assert "one by one" in text
    assert ".ccpr-docs/project/stack.md" in text


def test_constitution_step_no_longer_names_the_hosting_licensing_security_topics():
    text = _constitution_step_text().lower()

    assert "- hosting" not in text
    assert "- licensing (what the project's own licence is" not in text
    assert "- security (practices every change must keep" not in text


def test_constitution_step_keeps_legal_regimes_out_of_the_rules():
    text = _constitution_step_text()

    assert "regulatory:" in text
    assert "ccpr.config.yml" in text
    assert "GDPR" in text


def test_constitution_step_documents_the_file_format_and_stable_ids():
    text = _constitution_step_text()

    assert "## Must" in text and "## Should" in text
    assert "- C<n>: <one sentence>" in text
    assert "never reused" in text
    assert "git log" in text  # the highest id ever used is read from the history


def test_constitution_step_explains_the_empty_result_and_the_rerun():
    text = _constitution_step_text()

    assert "no rules" in text
    assert "re-run" in text.lower()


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


def _normalized_setup_step(step_id):
    text = (data_root() / "phases" / "setup" / f"{step_id}.md").read_text(encoding="utf-8")
    return " ".join(text.split())


def test_ask_step_asks_the_permission_mode_per_person_and_project_with_no_change_as_default():
    text = _normalized_setup_step("ask")

    assert "permission mode" in text
    assert "no change" in text
    assert "accept edits" in text and "auto" in text
    assert "`.claude/settings.local.json`" in text
    assert "only on request" in text
    assert "ccpr never sets a permission mode" not in text


def _numbered_item(text, marker):
    start = text.index(marker)
    following = re.search(r" \d+\. ", text[start:])
    return text[start : start + following.start()] if following else text[start:]


def test_ask_step_skips_the_permission_mode_question_when_headless():
    text = _normalized_setup_step("ask")
    item = text[text.index("**Permission mode**") : text.index("**Part 2")]

    assert "Headless, with no human to ask: `no change`, and the question is skipped." in item


def test_write_step_runs_permission_mode_only_for_a_chosen_mode_after_the_write():
    text = _normalized_setup_step("write")
    item = _numbered_item(text, "**Permission mode.**")

    assert "ccpr config permission-mode <acceptEdits|auto>" in text
    assert "On `no change` nothing is run" in text
    write_instruction = "run the same command again without `--dry-run`"
    assert text.index(write_instruction) < text.index("ccpr config permission-mode <acceptEdits|auto>")
    assert item.startswith("**Permission mode.** After the write is done")
    assert "Headless, nothing is run" in item


def _recipe_phases_item(number):
    text = " ".join((data_root() / "recipes" / "project-setup.md").read_text(encoding="utf-8").split())
    start = text.index(f" {number}. **")
    following = re.search(r" \d+\. \*\*", text[start + 4 :])
    return text[start : start + 4 + following.start()]


def test_recipe_says_ask_has_four_parts_with_one_selection_round_and_one_closing_summary():
    item = _recipe_phases_item(2)

    assert "2. **ask** --" in item
    assert "It asks in four parts: one selection round" in item
    assert "for `youtrack` one free-text block and then only the mapping gaps" in item
    assert "and one closing summary confirmed once" in item


def test_recipe_says_write_shows_the_diff_in_the_closing_summary_and_writes_once_that_is_confirmed():
    item = _recipe_phases_item(3)

    assert "then one `ccpr config write --answers <file> --dry-run` shows the diff in the closing summary" in item
    assert "once the human confirmed that summary (once, not per write)" in item
    assert "exactly one real `ccpr config write` follows" in item
