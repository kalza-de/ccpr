"""End-to-end: resolve and walk the real, shipped `software-project`
recipe (its `p0-discovery` to `p6-qa` phases) through the real
`python -m ccpr` entry point as a subprocess.

Like `test_cli_engine_bugfix_recipe.py`, the ccpr copy holds this
repo's own `agents/`, `recipes/` and `phases/` directories, so a
regression in the shipped files themselves fails these tests.
"""

from ccpr.paths import data_root
import json
import subprocess
from pathlib import Path

from _run_worktree_test_helpers import run_named
from _cli_engine_test_helpers import (
    REPO_ROOT,
    SHIPPED_DATA_ROOT,
    ccpr_argv,
    commit_all,
    ccpr_env,
    init_repo,
    make_project,
    run_ccpr,
    run_step_done,
)
import yaml
from ccpr.schema.frontmatter import extract_frontmatter

DISCOVERY = ".ccpr-docs/project/discovery.md"
DISCOVERY_SECTIONS = [
    "Starting Point",
    "Problem",
    "Target Audience",
    "Goals",
    "Alternatives",
    "Open Questions",
    "Decision",
]
STEPS = ["inventory", "analyse-code", "interview", "frame", "decide"]

# These tests call ccpr directly, so hooks (e.g. the permission prompt for judging a
# manual criterion) never run.
_CONFIG = """\
version: 1
work_items:
  provider: files
companion_level: step
commands:
  tests: "true"
"""


def _make_real_project(tmp_path):
    return make_project(tmp_path, config=_CONFIG, source_root=SHIPPED_DATA_ROOT)


def _write_discovery(project_root):
    path = project_root / DISCOVERY
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n\n".join(f"## {section}\n\ncontent." for section in DISCOVERY_SECTIONS)
    path.write_text(f"# Discovery\n\n{body}\n", encoding="utf-8")


def _start(project_root):
    started = run_ccpr(project_root, "runs", "start", "software-project", "--json")
    assert started.returncode == 0, started.stderr
    state = json.loads(started.stdout)
    assert state["recipe"] == "software-project"
    assert state["phase"] == "p0-discovery"
    return state


def _do_all_steps(project_root):
    for step in STEPS:
        assert run_step_done(project_root, step).returncode == 0


def _judge_p0(project_root):
    return run_ccpr(
        project_root,
        "gate-manual",
        "--judge",
        "exit[1]=pass",
        "--judge",
        "exit[2]=pass",
        "--non-interactive",
        "--json",
    )


def test_software_project_go_outcome_continues_into_p1(tmp_path):
    project_root = _make_real_project(tmp_path)
    _start(project_root)

    _write_discovery(project_root)
    _do_all_steps(project_root)
    action = json.loads(run_ccpr(project_root, "status", "--json").stdout)["next_action"]
    assert action["type"] == "record_outcome"
    assert action["options"] == ["go", "no_go"]
    assert run_ccpr(project_root, "outcome", "go").returncode == 0

    gate = _judge_p0(project_root)
    assert gate.returncode == 0
    assert json.loads(gate.stdout)["verdict"] == "passed"

    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    assert status["phase"] == "p1-concept"


def test_software_project_no_go_outcome_ends_the_run_as_rejected(tmp_path):
    project_root = _make_real_project(tmp_path)
    _start(project_root)

    _write_discovery(project_root)
    _do_all_steps(project_root)
    assert run_ccpr(project_root, "outcome", "no_go").returncode == 0

    gate = _judge_p0(project_root)
    assert gate.returncode == 0
    report = json.loads(gate.stdout)
    assert report["verdict"] == "passed"
    assert report["closed"] is True
    assert report["result"] == "rejected"
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []


# --- P1: concept ---------------------------------------------------------

CONCEPT = ".ccpr-docs/project/concept.md"
CONCEPT_SECTIONS = ["Features", "User Journeys", "Out of Scope", "Business Case", "Open Questions", "Scope Decision"]
P1_STEPS = ["features", "business-case", "scope"]


def _write_concept(project_root):
    path = project_root / CONCEPT
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n\n".join(f"## {section}\n\ncontent." for section in CONCEPT_SECTIONS)
    path.write_text(f"# Concept\n\n{body}\n", encoding="utf-8")


def _walk_p0_into_p1(project_root):
    _start(project_root)
    _write_discovery(project_root)
    _do_all_steps(project_root)
    assert run_ccpr(project_root, "outcome", "go").returncode == 0
    assert _judge_p0(project_root).returncode == 0
    state = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    assert state["phase"] == "p1-concept"


def _add_milestone(project_root, name="v1.0 MVP"):
    result = run_ccpr(project_root, "milestone", "add", name)
    assert result.returncode == 0, result.stderr


def _add_epic(project_root):
    result = run_ccpr(
        project_root,
        "item",
        "add",
        "--type",
        "epic",
        "--title",
        "MVP",
        "--priority",
        "high",
        "--milestone",
        "v1.0 MVP",
        "--json",
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["fields"]["id"]


def _p1_steps_done(project_root):
    for step in P1_STEPS:
        assert run_step_done(project_root, step).returncode == 0


def _judge_p1(project_root):
    return run_ccpr(
        project_root, "gate-manual", "--judge", "exit[3]=pass", "--judge", "exit[4]=pass", "--non-interactive", "--json"
    )


def test_software_project_p1_full_flow_binds_the_epic_and_passes_the_gate(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_p0_into_p1(project_root)

    _write_concept(project_root)
    _add_milestone(project_root)
    epic_id = _add_epic(project_root)
    bound = run_ccpr(project_root, "runs", "bind", epic_id, "--json")
    assert bound.returncode == 0, bound.stderr
    _p1_steps_done(project_root)

    gate = _judge_p1(project_root)

    assert gate.returncode == 0, gate.stdout
    assert json.loads(gate.stdout)["verdict"] == "passed"


def test_software_project_p1_gate_fails_without_a_bound_epic(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_p0_into_p1(project_root)
    _write_concept(project_root)
    _add_milestone(project_root)
    _p1_steps_done(project_root)

    gate = _judge_p1(project_root)

    assert gate.returncode == 1
    report = json.loads(gate.stdout)
    assert report["verdict"] == "failed"
    failing = [c for c in report["criteria"] if c["status"] == "fail"]
    assert len(failing) == 1
    assert "epic" in failing[0]["detail"].lower()


def test_software_project_started_at_p1_with_an_epic_needs_no_bind(tmp_path):
    project_root = _make_real_project(tmp_path)
    _add_milestone(project_root)
    epic_id = _add_epic(project_root)
    started = run_ccpr(
        project_root,
        "runs",
        "start",
        "software-project",
        "--at-phase",
        "p1-concept",
        "--work-item",
        epic_id,
        "--reason",
        "concept redo",
        "--json",
    )
    assert started.returncode == 0, started.stderr
    _write_concept(project_root)
    _p1_steps_done(project_root)

    gate = _judge_p1(project_root)

    assert gate.returncode == 0, gate.stdout
    assert json.loads(gate.stdout)["verdict"] == "passed"


def test_software_project_full_flow_closes_at_the_dod_and_refuses_it_while_a_document_is_gone(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_p0_into_p1(project_root)
    _write_concept(project_root)
    _add_milestone(project_root)
    run_ccpr(project_root, "runs", "bind", _add_epic(project_root))
    _p1_steps_done(project_root)
    assert _judge_p1(project_root).returncode == 0
    _walk_p2_to_proceed(project_root)
    _walk_p3_from_architecture(project_root)
    _finish_p4_planning(project_root)
    _finish_p5_sprint(project_root)
    _finish_p6_qa(project_root)

    status = run_ccpr(project_root, "status", "--json")
    assert json.loads(status.stdout)["next_action"]["type"] == "dod_due"
    concept = project_root / CONCEPT
    concept_text = concept.read_text(encoding="utf-8")
    concept.unlink()

    refused = run_ccpr(project_root, "gate", "--non-interactive", "--json")

    assert refused.returncode == 1
    failing = [c for c in json.loads(refused.stdout)["criteria"] if c["status"] == "fail"]
    assert len(failing) == 1
    assert "concept.md" in failing[0]["detail"]
    concept.write_text(concept_text, encoding="utf-8")
    closed = run_ccpr(project_root, "gate", "--non-interactive", "--json")
    assert closed.returncode == 0
    assert json.loads(closed.stdout)["verdict"] == "passed"
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []


# --- P2: validation ------------------------------------------------------

VALIDATION = ".ccpr-docs/project/validation.md"
VALIDATION_SECTIONS = ["Assumptions", "Technical Checks", "Evidence", "Verdict", "Decision"]
P2_STEPS = ["assumptions", "technical-check", "evidence", "verdict"]


def _write_validation(project_root):
    path = project_root / VALIDATION
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n\n".join(f"## {section}\n\ncontent." for section in VALIDATION_SECTIONS)
    path.write_text(f"# Validation\n\n{body}\n", encoding="utf-8")


def _judge_review_and_manual(project_root):
    return run_ccpr(
        project_root, "gate-manual", "--judge", "exit[1]=pass", "--judge", "exit[2]=pass", "--non-interactive", "--json"
    )


def _walk_into_p2(project_root):
    _walk_p0_into_p1(project_root)
    _write_concept(project_root)
    _add_milestone(project_root)
    assert run_ccpr(project_root, "runs", "bind", _add_epic(project_root)).returncode == 0
    _p1_steps_done(project_root)
    assert _judge_p1(project_root).returncode == 0
    state = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    assert state["phase"] == "p2-validation"


def _p2_steps_done(project_root):
    for step in P2_STEPS:
        assert run_step_done(project_root, step).returncode == 0


def _walk_p2_to_proceed(project_root):
    _write_validation(project_root)
    _p2_steps_done(project_root)
    assert run_ccpr(project_root, "outcome", "proceed").returncode == 0
    assert _judge_review_and_manual(project_root).returncode == 0


def test_software_project_p2_proceed_outcome_continues_into_p3(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p2(project_root)
    _write_validation(project_root)
    _p2_steps_done(project_root)
    action = json.loads(run_ccpr(project_root, "status", "--json").stdout)["next_action"]
    assert action["type"] == "record_outcome"
    assert action["options"] == ["proceed", "stop"]
    assert run_ccpr(project_root, "outcome", "proceed").returncode == 0

    assert _judge_review_and_manual(project_root).returncode == 0

    assert _phase_of(project_root) == "p3-architecture"


def test_software_project_p2_stop_outcome_ends_the_run_as_rejected(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p2(project_root)
    _write_validation(project_root)
    _p2_steps_done(project_root)
    assert run_ccpr(project_root, "outcome", "stop").returncode == 0

    gate = _judge_review_and_manual(project_root)

    assert gate.returncode == 0, gate.stdout
    report = json.loads(gate.stdout)
    assert report["verdict"] == "passed"
    assert report["closed"] is True
    assert report["result"] == "rejected"


# --- P3: architecture, ux, security -------------------------------------

ARCHITECTURE = ".ccpr-docs/project/architecture.md"
ARCHITECTURE_SECTIONS = [
    "Stack",
    "Components",
    "Data Model",
    "Interfaces",
    "Non-Functional Requirements",
    "Decisions",
    "Test Strategy",
    "Infrastructure",
    "Open Questions",
]
P3_ARCHITECTURE_STEPS = ["architecture", "infrastructure", "specialize/ask", "specialize/facts", "specialize/apply"]
STACK = ".ccpr-docs/project/stack.md"
STACK_SECTIONS = ["Facts", "Agent Rules"]
UX = ".ccpr-docs/project/ux.md"
UX_SECTIONS = ["Decision", "User Flows", "Screens", "Accessibility", "Dark Mode"]
P3_UX_STEPS = ["need", "design"]
SECURITY = ".ccpr-docs/project/security.md"
SECURITY_SECTIONS = [
    "Assets",
    "Threat Model",
    "Authentication",
    "Authorization",
    "Data Protection",
    "API Security",
    "Threat Coverage",
    "Accepted Risks",
    "Open Questions",
]
P3_SECURITY_STEPS = ["threats", "controls"]


def _write_document(project_root, relative_path, title, sections):
    path = project_root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n\n".join(f"## {section}\n\ncontent." for section in sections)
    path.write_text(f"# {title}\n\n{text}\n", encoding="utf-8")


def _write_architecture(project_root):
    _write_document(project_root, ARCHITECTURE, "Architecture", ARCHITECTURE_SECTIONS)
    _write_document(project_root, STACK, "Stack", STACK_SECTIONS)


def _judge_p3_architecture(project_root):
    return run_ccpr(
        project_root,
        "gate-manual",
        "--judge",
        "exit[1]=pass",
        "--judge",
        "exit[2]=pass",
        "--judge",
        "exit[4]=pass",
        "--judge",
        "exit[5]=pass",
        "--non-interactive",
        "--json",
    )


def _write_ux(project_root):
    _write_document(project_root, UX, "UX", UX_SECTIONS)


def _write_security(project_root):
    _write_document(project_root, SECURITY, "Security", SECURITY_SECTIONS)


def _steps_done(project_root, steps):
    for step in steps:
        assert run_step_done(project_root, step).returncode == 0


def _phase_of(project_root):
    return json.loads(run_ccpr(project_root, "status", "--json").stdout)["phase"]


def _walk_into_p3_architecture(project_root):
    _walk_into_p2(project_root)
    _walk_p2_to_proceed(project_root)
    assert _phase_of(project_root) == "p3-architecture"


def _finish_p3_architecture(project_root):
    _write_architecture(project_root)
    _steps_done(project_root, P3_ARCHITECTURE_STEPS)
    assert _judge_p3_architecture(project_root).returncode == 0
    assert _phase_of(project_root) == "p3-ux"


def _finish_p3_ux(project_root):
    _write_ux(project_root)
    _steps_done(project_root, P3_UX_STEPS)
    assert _judge_review_and_manual(project_root).returncode == 0
    assert _phase_of(project_root) == "p3-security"


def _finish_p3_security(project_root):
    _write_security(project_root)
    _steps_done(project_root, P3_SECURITY_STEPS)
    assert _judge_review_and_manual(project_root).returncode == 0
    assert _phase_of(project_root) == "p4-planning"


def _walk_p3_from_architecture(project_root):
    _finish_p3_architecture(project_root)
    _finish_p3_ux(project_root)
    _finish_p3_security(project_root)
    assert _phase_of(project_root) == "p4-planning"


# --- P4: planning ---------------------------------------------------------

PLAN = ".ccpr-docs/project/plan.md"
PLAN_SECTIONS = ["Backlog", "Order", "Setup", "Plan Decision", "Open Questions"]
P4_STEPS = ["backlog", "setup", "test-env/ensure", "test-env/configure", "create-items", "retro/reflect"]


RETRO_SECTIONS = ["What happened", "Went well", "Went wrong", "Instincts", "Proposals"]


def _retro_path(status):
    return f".ccpr-docs/retros/{status['run']}-{status['phase']}-{status['iteration']}.md"


def _write_retro(project_root):
    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    _write_document(project_root, _retro_path(status), f"Retro: {status['run']}", RETRO_SECTIONS)


def _write_plan(project_root):
    _write_document(project_root, PLAN, "Plan", PLAN_SECTIONS)


def _bound_epic(project_root):
    return json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"][0]["work_item"]


def _add_story(project_root, title):
    result = run_ccpr(
        project_root,
        "item",
        "add",
        "--type",
        "story",
        "--title",
        title,
        "--priority",
        "high",
        "--parent",
        _bound_epic(project_root),
        "--milestone",
        "v1.0 MVP",
        "--json",
    )
    assert result.returncode == 0, result.stderr


def _judge_p4(project_root):
    return run_ccpr(
        project_root, "gate-manual", "--judge", "exit[4]=pass", "--judge", "exit[5]=pass", "--non-interactive", "--json"
    )


def _walk_into_p4(project_root):
    _walk_into_p3_architecture(project_root)
    _walk_p3_from_architecture(project_root)


def _finish_p4_planning(project_root):
    _write_plan(project_root)
    _write_retro(project_root)
    _add_story(project_root, "Login")
    _steps_done(project_root, P4_STEPS)
    assert _judge_p4(project_root).returncode == 0


def test_p4_step_prompts_carry_the_rules_the_engine_cannot_check():
    # Prose rules with no mechanical check: the gate runs commands without a shell,
    # devops must not sweep unrelated files into its commit, and the config answers
    # are built from `ccpr config show --json`, not retyped.
    setup = (data_root() / "phases/p4-planning/setup.md").read_text(encoding="utf-8")
    ensure = (data_root() / "phases/test-env/ensure.md").read_text(encoding="utf-8")
    configure = (data_root() / "phases/test-env/configure.md").read_text(encoding="utf-8")
    create_items = (data_root() / "phases/p4-planning/create-items.md").read_text(encoding="utf-8")

    assert "without a shell" in setup
    assert "git add <paths>" in setup
    assert "never `git add -A`" in setup
    assert "exits 5" not in setup
    assert "exits 5" in ensure
    assert "git add <paths>" in ensure
    assert "without a shell" in ensure
    assert "without a shell" in configure
    assert "exists: false" in configure
    assert "config show --json" in configure
    assert "exists: false" not in create_items
    assert "ccpr item set" in create_items


# --- P5: sprint -----------------------------------------------------------

SPRINT = ".ccpr-docs/project/sprint.md"
SPRINT_SECTIONS = ["Sprint Goal", "Proposal", "Items", "Implementation", "Review", "Sprint Decision", "Open Questions"]
P5_STEPS = ["plan", "start", "build", "close-stories", "retro/reflect", "holistic-review/review"]


def _write_sprint(project_root):
    _write_document(project_root, SPRINT, "Sprint", SPRINT_SECTIONS)


def _epic_items(project_root):
    listed = run_ccpr(project_root, "item", "list", "--json", "--epic", _bound_epic(project_root))
    assert listed.returncode == 0, listed.stderr
    return json.loads(listed.stdout)


def _item_id(project_root):
    return _epic_items(project_root)[0]["fields"]["id"]


def _start_sprint_with_item(project_root, state="done"):
    started = run_ccpr(project_root, "sprint", "start", "--json")
    assert started.returncode == 0, started.stderr
    sprint = json.loads(started.stdout)["sprint"]
    item = _item_id(project_root)
    assert run_ccpr(project_root, "item", "set", item, "--sprint", sprint).returncode == 0
    assert run_ccpr(project_root, "item", "set", item, "--state", state).returncode == 0
    return sprint


def _write_holistic_report(project_root):
    """The report of the holistic review: for a sprint in its worktree its range is the `review_range` of
    `ccpr status` (`base_commit` the fork point, `reviewed_head` the sprint branch tip), else `iteration_base..HEAD`.
    """
    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    if "sprint_worktree" in status:
        head_ref, base = (
            status["review_range"]["head"],
            _git_out(project_root, "merge-base", status["review_range"]["base"], status["review_range"]["head"]),
        )
    else:
        head_ref, base = "HEAD", status["iteration_base"]
    head = _git_out(project_root, "rev-parse", head_ref)
    path = project_root / f".ccpr-docs/reviews/{status['run']}-{status['phase']}-{status['iteration']}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    sections = "\n\n".join(f"### {s}\n\ncontent." for s in ("Critical", "Important", "Notes", "Verdict"))
    path.write_text(
        f"---\nbase_commit: {base}\nreviewed_head: {head}\nverdict: passed\n---\n{sections}\n",
        encoding="utf-8",
    )


def _git_out(project_root, *args):
    return subprocess.run(["git", *args], cwd=project_root, capture_output=True, text=True, check=True).stdout.strip()


def _build_something_in_the_sprint_worktree(project_root):
    """What a merged item leaves: a commit on the sprint branch, in the sprint worktree."""
    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    worktree = Path(status["sprint_worktree"])
    (worktree / "built-in-the-sprint.txt").write_text("built\n", encoding="utf-8")
    _git_out(worktree, "add", "built-in-the-sprint.txt")
    _git_out(worktree, "commit", "-q", "-m", "feat: built in the sprint")


def _prepare_p5_gate(project_root, item_state="done"):
    _write_sprint(project_root)
    commit_all(project_root, "sprint proposal")  # `ccpr sprint start` needs a clean checkout
    _start_sprint_with_item(project_root, item_state)
    _build_something_in_the_sprint_worktree(project_root)
    _steps_done(project_root, P5_STEPS)
    _write_retro(project_root)
    _write_holistic_report(project_root)


def _judge_p5(project_root):
    return run_ccpr(
        project_root,
        "gate-manual",
        "--judge",
        "exit[6]=pass",
        "--judge",
        "exit[7]=pass",
        "--judge",
        "exit[8]=pass",
        "--non-interactive",
        "--json",
    )


def _walk_into_p5(project_root):
    _walk_into_p4(project_root)
    _finish_p4_planning(project_root)
    assert _phase_of(project_root) == "p5-sprint"


def _finish_p5_sprint(project_root):
    _prepare_p5_gate(project_root)
    assert _judge_p5(project_root).returncode == 0
    decision = json.loads(run_ccpr(project_root, "status", "--json").stdout)["decisions_open"][0]
    assert run_ccpr(project_root, "decide", decision, "phase-complete").returncode == 0


def test_software_project_p5_failed_gate_then_fix_then_retry_keeps_the_report_fresh(tmp_path):
    # A failed attempt commits engine state; the holistic report must survive that.
    project_root = _make_real_project(tmp_path)
    _walk_into_p5(project_root)
    _prepare_p5_gate(project_root, item_state="in-progress")
    assert _judge_p5(project_root).returncode == 1
    assert run_ccpr(project_root, "item", "set", _item_id(project_root), "--state", "done").returncode == 0

    retry = _judge_p5(project_root)

    assert retry.returncode == 0, retry.stdout
    assert json.loads(retry.stdout)["verdict"] == "passed"


def test_shipped_software_project_recipe_resolves_with_p5_sprint_and_its_step_refs(tmp_path):
    # `ccpr check` resolves the recipe, the p5-sprint phase and its step refs.
    check = subprocess.run(
        ccpr_argv("check"),
        cwd=str(init_repo(tmp_path / "project")),
        capture_output=True,
        text=True,
        env=ccpr_env(REPO_ROOT / "src"),
    )
    assert check.returncode == 0, check.stdout + check.stderr


def test_p5_step_prompts_carry_the_rules_the_engine_cannot_check():
    start = (data_root() / "phases/p5-sprint/start.md").read_text(encoding="utf-8")
    close = (data_root() / "phases/p5-sprint/close-stories.md").read_text(encoding="utf-8")
    build = " ".join((data_root() / "phases/p5-sprint/build.md").read_text(encoding="utf-8").split())
    plan = (data_root() / "phases/p5-sprint/plan.md").read_text(encoding="utf-8")

    assert "ccpr sprint start" in start
    assert "--state ready" in start and "--depends-on" in start
    assert "--clear-sprint" in close
    assert "--state done" not in close, "done comes from `ccpr item accept` during build"
    assert "depends_on" in plan and "Open Questions" in plan
    # the rules that keep the engine's commits on main and the worktree's state copy unused
    assert "stays on its base branch (`sprint_base` in `ccpr runs --json`, usually `main`)" in build
    assert "subagents never run `ccpr`" in build
    assert (
        "git -C <sprint worktree> diff --name-only refs/heads/<sprint-branch>...refs/heads/item/<id>" in build
        and "protected-path check" in build
    )
    assert "finds the project root through the git common directory" in build
    assert "Before each item" in build and "needs a human" in build and "Never repair" in build
    assert "apart from `.claude/agent-memory/`" in build
    assert "stop the whole step" in build and "failed `ccpr` write" in build
    assert "separate rejection counter" in build and "is not reset by a rejection" in build
    assert 'git -C <sprint worktree> merge --no-ff -m "' in build
    assert "git -C <project root> worktree remove --force" in build
    assert "One item per session" in build and "no item was built" in build
    assert "item/<id>" in build
    assert "must never be used" in build
    assert "ccpr sprint next-item" in build
    assert "ccpr item resolve <id>" in build and "ccpr item accept <id>" in build
    assert "ccpr item reject <id>" in build and "ccpr item ask <id>" in build
    assert "git -C <worktree> add <paths>" in build
    assert "at most 3" in build


def test_the_implement_and_review_steps_are_gone_and_build_is_the_one_unattended_step():
    phase = data_root() / "phases" / "p5-sprint"
    assert not (phase / "implement.md").exists() and not (phase / "review.md").exists()
    unattended = []
    for path in sorted((data_root() / "phases").glob("*/*.md")):
        text = path.read_text(encoding="utf-8")
        if text.startswith("---\n") and "unattended: true" in text.split("\n---", 1)[0]:
            unattended.append(f"{path.parent.name}/{path.name}")
    assert unattended == ["p5-sprint/build.md"]


def test_software_project_p5_decide_off_the_base_branch_is_refused_with_the_way_out(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p5(project_root)
    _prepare_p5_gate(project_root)
    assert _judge_p5(project_root).returncode == 0
    decision_id = json.loads(run_ccpr(project_root, "status", "--json").stdout)["decisions_open"][0]
    assert _git_out(project_root, "branch", "--show-current") == "main"  # the sprint is in its worktree
    _git_out(project_root, "checkout", "-q", "--detach")
    head_before = _git_out(project_root, "rev-parse", "HEAD")

    result = run_ccpr(project_root, "decide", decision_id, "next-iteration")

    assert result.returncode == 1
    assert "detached HEAD, not on 'main', the branch the sprint started from" in result.stderr
    assert f"check it out with `git -C {project_root} checkout main`, then decide again" in result.stderr
    assert _git_out(project_root, "rev-parse", "HEAD") == head_before
    assert _git_out(project_root, "status", "--porcelain") == ""
    assert run_named(result.stderr, "checkout main").returncode == 0  # the way out, as printed
    assert run_ccpr(project_root, "decide", decision_id, "next-iteration").returncode == 0


def test_software_project_p5_next_iteration_starts_a_new_sprint_with_its_own_report(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p5(project_root)
    _prepare_p5_gate(project_root)
    first = json.loads(run_ccpr(project_root, "sprint", "list", "--json").stdout)[0]["name"]
    assert _judge_p5(project_root).returncode == 0
    before = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    sprint_worktree = Path(before["sprint_worktree"])
    assert _git_out(project_root, "branch", "--show-current") == "main"
    assert sprint_worktree.is_dir() and _git_out(sprint_worktree, "branch", "--show-current").startswith("sprint/")
    decided = run_ccpr(project_root, "decide", before["decisions_open"][0], "next-iteration")
    assert decided.returncode == 0, decided.stderr
    assert "removed worktree" in decided.stdout and "deleted branch sprint/" in decided.stdout
    assert _git_out(project_root, "branch", "--show-current") == "main"
    assert not sprint_worktree.exists()
    assert _git_out(project_root, "log", "--merges", "-1", "--format=%s").startswith("Merge branch 'sprint/")

    second = run_ccpr(project_root, "sprint", "start", "--json")

    assert second.returncode == 0, second.stderr
    assert json.loads(second.stdout)["sprint"] != first
    after = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    assert after["phase"] == "p5-sprint"
    assert after["iteration"] == before["iteration"] + 1
    assert after["iteration_base"] != before["iteration_base"]
    old_report = project_root / f".ccpr-docs/reviews/{before['run']}-p5-sprint-{before['iteration']}.md"
    assert old_report.is_file()
    _steps_done(project_root, P5_STEPS)
    gate = json.loads(run_ccpr(project_root, "gate", "--non-interactive", "--json").stdout)
    holistic = [c for c in gate["criteria"] if c["id"] == "exit[5]"][0]
    assert holistic["status"] == "fail"
    assert f"{before['run']}-p5-sprint-{after['iteration']}.md" in holistic["detail"]


# --- P6: quality assurance -----------------------------------------------

QA = ".ccpr-docs/project/qa.md"
QA_SECTIONS = ["Test Plan", "Results", "Findings", "Fixes", "QA Decision", "Open Questions"]
P6_STEPS = ["plan", "test", "triage", "fix", "close-fixes", "retro/reflect", "holistic-review/review"]


def _write_qa(project_root):
    _write_document(project_root, QA, "QA", QA_SECTIONS)


def _judge_p6(project_root):
    return run_ccpr(
        project_root,
        "gate-manual",
        "--judge",
        "exit[5]=pass",
        "--judge",
        "exit[6]=pass",
        "--judge",
        "exit[7]=pass",
        "--judge",
        "exit[8]=pass",
        "--non-interactive",
        "--json",
    )


def _prepare_p6_gate(project_root):
    _write_qa(project_root)
    _steps_done(project_root, P6_STEPS)
    _write_retro(project_root)
    _write_holistic_report(project_root)


def _walk_into_p6(project_root):
    _walk_into_p5(project_root)
    _finish_p5_sprint(project_root)
    assert _phase_of(project_root) == "p6-qa"


def _finish_p6_qa(project_root):
    _prepare_p6_gate(project_root)
    assert _judge_p6(project_root).returncode == 0


def test_software_project_p6_gate_names_an_open_epic_bug_and_passes_once_it_is_done(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p6(project_root)
    _prepare_p6_gate(project_root)
    bug = json.loads(
        run_ccpr(
            project_root,
            "item",
            "add",
            "--type",
            "bug",
            "--title",
            "Crash on login",
            "--priority",
            "high",
            "--parent",
            _bound_epic(project_root),
            "--json",
        ).stdout
    )
    blocked = _judge_p6(project_root)
    assert blocked.returncode == 1
    failing = [c for c in json.loads(blocked.stdout)["criteria"] if c["status"] == "fail"]
    assert [c["id"] for c in failing] == ["exit[2]"]
    assert "Crash on login" in failing[0]["detail"]
    assert run_ccpr(project_root, "item", "set", bug["fields"]["id"], "--state", "done").returncode == 0

    gate = _judge_p6(project_root)

    assert gate.returncode == 0, gate.stdout


def _steps_of(phase_id):
    manifest = data_root() / "phases" / phase_id / "manifest.md"
    return yaml.safe_load(extract_frontmatter(manifest.read_text(encoding="utf-8")).text)["steps"]


def test_the_retro_is_the_last_step_of_p4_and_lands_before_the_holistic_review_in_p5_and_p6():
    # The instinct commits touch files outside `.ccpr-state/`, so they must come
    # before the holistic review or its report is stale.
    assert _steps_of("p4-planning")[-1] == "retro/reflect"
    for phase_id in ("p5-sprint", "p6-qa"):
        steps = _steps_of(phase_id)
        assert steps.index("retro/reflect") + 1 == steps.index("holistic-review/review")


def test_p6_step_prompts_carry_the_rules_the_engine_cannot_check():
    plan = (data_root() / "phases/p6-qa/plan.md").read_text(encoding="utf-8")
    triage = (data_root() / "phases/p6-qa/triage.md").read_text(encoding="utf-8")
    fix = (data_root() / "phases/p6-qa/fix.md").read_text(encoding="utf-8")

    assert "every control" in plan
    assert "--type bug" in triage
    assert "--clear-parent" in triage
    assert "git add <paths>" in fix
    assert "You cannot change work items" in fix
    assert "--state done" not in fix
    assert "close-fixes" in fix
    assert "`## Results`" in fix
    test = (data_root() / "phases/p6-qa/test.md").read_text(encoding="utf-8")
    assert "close-fixes" in test
    close = (data_root() / "phases/p6-qa/close-fixes.md").read_text(encoding="utf-8")
    assert "--state done" in close
    assert "ccpr item list --epic" in close
