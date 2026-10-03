"""End-to-end: resolve and walk the real, shipped `software-project`
recipe (its `p0-discovery` to `p6-qa` phases) through the real
`bin/ccpr` entry point as a subprocess.

Like `test_cli_engine_bugfix_recipe.py`, the `.ccpr/` layout copies this
repo's own `agents/`, `recipes/` and `phases/` directories, so a
regression in the shipped files themselves fails these tests.
"""

import json
import subprocess
import sys

from _cli_engine_test_helpers import REPO_ROOT, make_project, run_ccpr
from ccpr._vendor import yaml
from ccpr.schema.frontmatter import extract_frontmatter

DISCOVERY = "docs/project/discovery.md"
DISCOVERY_SECTIONS = ["Starting Point", "Problem", "Target Audience", "Goals", "Alternatives", "Open Questions", "Decision"]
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
    return make_project(tmp_path, config=_CONFIG, source_root=REPO_ROOT)


def _write_discovery(project_root, sections=DISCOVERY_SECTIONS):
    path = project_root / DISCOVERY
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n\n".join(f"## {section}\n\ncontent." for section in sections)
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
        assert run_ccpr(project_root, "step", "done", step).returncode == 0


def _judge_p0(project_root):
    return run_ccpr(
        project_root,
        "gate",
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


def test_software_project_gate_fails_when_a_discovery_section_is_missing(tmp_path):
    project_root = _make_real_project(tmp_path)
    _start(project_root)

    _write_discovery(project_root, [s for s in DISCOVERY_SECTIONS if s != "Alternatives"])
    _do_all_steps(project_root)
    assert run_ccpr(project_root, "outcome", "go").returncode == 0

    gate = _judge_p0(project_root)
    assert gate.returncode == 1
    report = json.loads(gate.stdout)
    assert report["verdict"] == "failed"
    artifact = [c for c in report["criteria"] if c["id"] == "exit[0]"][0]
    assert artifact["status"] == "fail"
    assert "Alternatives" in artifact["detail"]


def test_software_project_gate_fails_when_the_decision_section_is_missing(tmp_path):
    project_root = _make_real_project(tmp_path)
    _start(project_root)

    _write_discovery(project_root, [s for s in DISCOVERY_SECTIONS if s != "Decision"])
    _do_all_steps(project_root)
    assert run_ccpr(project_root, "outcome", "go").returncode == 0

    report = json.loads(_judge_p0(project_root).stdout)
    assert report["verdict"] == "failed"
    assert "Decision" in [c for c in report["criteria"] if c["id"] == "exit[0]"][0]["detail"]


def test_software_project_unjudged_gate_is_pending_with_the_right_judges(tmp_path):
    project_root = _make_real_project(tmp_path)
    _start(project_root)
    _write_discovery(project_root)
    _do_all_steps(project_root)
    assert run_ccpr(project_root, "outcome", "go").returncode == 0

    gate = run_ccpr(project_root, "gate", "--non-interactive", "--json")

    report = json.loads(gate.stdout)
    assert report["verdict"] is None
    by_type = {c["type"]: c for c in report["criteria"]}
    assert by_type["artifact"]["status"] == "pass"
    assert by_type["review"]["status"] == "pending"
    assert by_type["review"]["judge"] == "business-analyst"
    assert by_type["manual"]["status"] == "pending"
    assert by_type["manual"]["judge"] is None


def test_software_project_requires_an_outcome_before_the_gate(tmp_path):
    project_root = _make_real_project(tmp_path)
    _start(project_root)
    _do_all_steps(project_root)

    status = run_ccpr(project_root, "status", "--json")
    action = json.loads(status.stdout)["next_action"]
    assert action["type"] == "record_outcome"
    assert action["options"] == ["go", "no_go"]


# --- P1: concept ---------------------------------------------------------

CONCEPT = "docs/project/concept.md"
CONCEPT_SECTIONS = ["Features", "User Journeys", "Out of Scope", "Business Case", "Open Questions", "Scope Decision"]
P1_STEPS = ["features", "business-case", "scope"]


def _write_concept(project_root, sections=CONCEPT_SECTIONS):
    path = project_root / CONCEPT
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n\n".join(f"## {section}\n\ncontent." for section in sections)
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


def _add_epic(project_root, milestone="v1.0 MVP"):
    milestone_args = ["--milestone", milestone] if milestone else []
    result = run_ccpr(
        project_root, "item", "add", "--type", "epic", "--title", "MVP", "--priority", "high", *milestone_args, "--json"
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["fields"]["id"]


def _p1_steps_done(project_root):
    for step in P1_STEPS:
        assert run_ccpr(project_root, "step", "done", step).returncode == 0


def _judge_p1(project_root):
    return run_ccpr(project_root, "gate", "--judge", "exit[3]=pass", "--judge", "exit[4]=pass", "--non-interactive", "--json")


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


def test_software_project_p1_unjudged_gate_names_the_right_judges(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_p0_into_p1(project_root)
    _write_concept(project_root)
    _add_milestone(project_root)
    run_ccpr(project_root, "runs", "bind", _add_epic(project_root))
    _p1_steps_done(project_root)

    report = json.loads(run_ccpr(project_root, "gate", "--non-interactive", "--json").stdout)

    by_type = {c["type"]: c for c in report["criteria"]}
    assert by_type["artifact"]["status"] == "pass"
    assert by_type["review"]["judge"] == "system-architekt"
    assert by_type["review"]["status"] == "pending"
    assert by_type["manual"]["judge"] is None
    assert by_type["manual"]["status"] == "pending"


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


def test_software_project_p1_gate_fails_without_a_milestone(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_p0_into_p1(project_root)
    _write_concept(project_root)
    run_ccpr(project_root, "runs", "bind", _add_epic(project_root, milestone=None))
    _p1_steps_done(project_root)

    gate = _judge_p1(project_root)

    assert gate.returncode == 1
    failing = [c for c in json.loads(gate.stdout)["criteria"] if c["status"] == "fail"]
    assert len(failing) == 1
    assert "milestone" in failing[0]["detail"].lower()


def test_software_project_p1_gate_fails_when_a_concept_section_is_missing(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_p0_into_p1(project_root)
    _write_concept(project_root, [s for s in CONCEPT_SECTIONS if s != "Scope Decision"])
    _add_milestone(project_root)
    run_ccpr(project_root, "runs", "bind", _add_epic(project_root))
    _p1_steps_done(project_root)

    report = json.loads(_judge_p1(project_root).stdout)

    assert report["verdict"] == "failed"
    artifact = [c for c in report["criteria"] if c["type"] == "artifact"][0]
    assert artifact["status"] == "fail"
    assert "Scope Decision" in artifact["detail"]


def test_software_project_started_at_p1_with_an_epic_needs_no_bind(tmp_path):
    project_root = _make_real_project(tmp_path)
    _add_milestone(project_root)
    epic_id = _add_epic(project_root)
    started = run_ccpr(
        project_root, "runs", "start", "software-project", "--at-phase", "p1-concept", "--work-item", epic_id,
        "--reason", "concept redo", "--json"
    )
    assert started.returncode == 0, started.stderr
    _write_concept(project_root)
    _p1_steps_done(project_root)

    gate = _judge_p1(project_root)

    assert gate.returncode == 0, gate.stdout
    assert json.loads(gate.stdout)["verdict"] == "passed"


def test_software_project_full_flow_through_p3_then_dod_closes_the_run(tmp_path):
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

    closed = run_ccpr(project_root, "gate", "--non-interactive", "--json")
    assert closed.returncode == 0
    assert json.loads(closed.stdout)["verdict"] == "passed"
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []


def test_software_project_dod_fails_when_the_concept_document_is_gone(tmp_path):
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
    (project_root / CONCEPT).unlink()

    gate = run_ccpr(project_root, "gate", "--non-interactive", "--json")

    assert gate.returncode == 1
    failing = [c for c in json.loads(gate.stdout)["criteria"] if c["status"] == "fail"]
    assert len(failing) == 1
    assert "concept.md" in failing[0]["detail"]


# --- P2: validation ------------------------------------------------------

VALIDATION = "docs/project/validation.md"
VALIDATION_SECTIONS = ["Assumptions", "Technical Checks", "Evidence", "Verdict", "Decision"]
P2_STEPS = ["assumptions", "technical-check", "evidence", "verdict"]


def _write_validation(project_root, sections=VALIDATION_SECTIONS):
    path = project_root / VALIDATION
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n\n".join(f"## {section}\n\ncontent." for section in sections)
    path.write_text(f"# Validation\n\n{body}\n", encoding="utf-8")


def _judge_review_and_manual(project_root):
    return run_ccpr(project_root, "gate", "--judge", "exit[1]=pass", "--judge", "exit[2]=pass", "--non-interactive", "--json")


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
        assert run_ccpr(project_root, "step", "done", step).returncode == 0


def _walk_p2_to_proceed(project_root):
    _write_validation(project_root)
    _p2_steps_done(project_root)
    assert run_ccpr(project_root, "outcome", "proceed").returncode == 0
    assert _judge_review_and_manual(project_root).returncode == 0


def test_software_project_p2_proceed_outcome_continues_to_the_definition_of_done(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p2(project_root)

    _walk_p2_to_proceed(project_root)

    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    assert status["phase"] == "p3-architecture"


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


def test_software_project_p2_requires_an_outcome_before_the_gate(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p2(project_root)
    _p2_steps_done(project_root)

    action = json.loads(run_ccpr(project_root, "status", "--json").stdout)["next_action"]

    assert action["type"] == "record_outcome"
    assert action["options"] == ["proceed", "stop"]


def test_software_project_p2_gate_fails_when_the_evidence_section_is_missing(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p2(project_root)
    _write_validation(project_root, [s for s in VALIDATION_SECTIONS if s != "Evidence"])
    _p2_steps_done(project_root)
    assert run_ccpr(project_root, "outcome", "proceed").returncode == 0

    gate = _judge_review_and_manual(project_root)

    assert gate.returncode == 1
    report = json.loads(gate.stdout)
    assert report["verdict"] == "failed"
    artifact = [c for c in report["criteria"] if c["type"] == "artifact"][0]
    assert artifact["status"] == "fail"
    assert "Evidence" in artifact["detail"]


def test_software_project_p2_unjudged_gate_names_konzeptor_and_leaves_manual_to_the_human(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p2(project_root)
    _write_validation(project_root)
    _p2_steps_done(project_root)
    assert run_ccpr(project_root, "outcome", "proceed").returncode == 0

    report = json.loads(run_ccpr(project_root, "gate", "--non-interactive", "--json").stdout)

    by_type = {c["type"]: c for c in report["criteria"]}
    assert by_type["artifact"]["status"] == "pass"
    assert by_type["review"]["judge"] == "konzeptor"
    assert by_type["review"]["status"] == "pending"
    assert by_type["manual"]["judge"] is None
    assert by_type["manual"]["status"] == "pending"


# --- P3: architecture, ux, security -------------------------------------

ARCHITECTURE = "docs/project/architecture.md"
ARCHITECTURE_SECTIONS = [
    "Stack", "Components", "Data Model", "Interfaces", "Non-Functional Requirements",
    "Decisions", "Test Strategy", "Infrastructure", "Open Questions",
]
P3_ARCHITECTURE_STEPS = ["architecture", "infrastructure", "specialize/facts", "specialize/apply"]
STACK = "docs/project/stack.md"
STACK_SECTIONS = ["Facts", "Agent Rules"]
UX = "docs/project/ux.md"
UX_SECTIONS = ["Decision", "User Flows", "Screens", "Accessibility", "Dark Mode"]
P3_UX_STEPS = ["need", "design"]
SECURITY = "docs/project/security.md"
SECURITY_SECTIONS = [
    "Assets", "Threat Model", "Authentication", "Authorization", "Data Protection",
    "API Security", "Threat Coverage", "Accepted Risks", "Open Questions",
]
P3_SECURITY_STEPS = ["threats", "controls"]


def _write_document(project_root, relative_path, title, sections, body="content."):
    path = project_root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n\n".join(f"## {section}\n\n{body}" for section in sections)
    path.write_text(f"# {title}\n\n{text}\n", encoding="utf-8")


def _write_architecture(project_root, sections=ARCHITECTURE_SECTIONS, stack_sections=STACK_SECTIONS):
    _write_document(project_root, ARCHITECTURE, "Architecture", sections)
    if stack_sections is not None:
        _write_document(project_root, STACK, "Stack", stack_sections)


def _judge_p3_architecture(project_root):
    return run_ccpr(
        project_root,
        "gate",
        "--judge", "exit[1]=pass",
        "--judge", "exit[2]=pass",
        "--judge", "exit[4]=pass",
        "--judge", "exit[5]=pass",
        "--non-interactive",
        "--json",
    )


def _write_ux(project_root, sections=UX_SECTIONS, body="content."):
    _write_document(project_root, UX, "UX", sections, body)


def _write_no_ux(project_root):
    _write_ux(project_root, body="not applicable -- no user interface (see Decision)")


def _write_security(project_root, sections=SECURITY_SECTIONS):
    _write_document(project_root, SECURITY, "Security", sections)


def _steps_done(project_root, steps):
    for step in steps:
        assert run_ccpr(project_root, "step", "done", step).returncode == 0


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


def _finish_p3_ux(project_root, write=_write_ux):
    write(project_root)
    _steps_done(project_root, P3_UX_STEPS)
    assert _judge_review_and_manual(project_root).returncode == 0
    assert _phase_of(project_root) == "p3-security"


def _finish_p3_security(project_root):
    _write_security(project_root)
    _steps_done(project_root, P3_SECURITY_STEPS)
    assert _judge_review_and_manual(project_root).returncode == 0
    assert _phase_of(project_root) == "p4-planning"


def _walk_into_p3_ux(project_root):
    _walk_into_p3_architecture(project_root)
    _finish_p3_architecture(project_root)


def _walk_into_p3_security(project_root):
    _walk_into_p3_ux(project_root)
    _finish_p3_ux(project_root)


def _walk_p3_from_architecture(project_root):
    _finish_p3_architecture(project_root)
    _finish_p3_ux(project_root)
    _finish_p3_security(project_root)
    assert _phase_of(project_root) == "p4-planning"


def _assert_gate_fails_on_missing_section(project_root, section, judge=None):
    gate = (judge or _judge_review_and_manual)(project_root)
    assert gate.returncode == 1
    report = json.loads(gate.stdout)
    assert report["verdict"] == "failed"
    failing = [c for c in report["criteria"] if c["type"] == "artifact" and c["status"] == "fail"]
    assert len(failing) == 1
    assert section in failing[0]["detail"]


def _assert_pending_judges(project_root, review_judge):
    report = json.loads(run_ccpr(project_root, "gate", "--non-interactive", "--json").stdout)
    by_type = {c["type"]: c for c in report["criteria"]}
    assert by_type["artifact"]["status"] == "pass"
    assert by_type["review"]["judge"] == review_judge
    assert by_type["review"]["status"] == "pending"
    assert by_type["manual"]["judge"] is None
    assert by_type["manual"]["status"] == "pending"


def test_software_project_p3_full_flow_with_a_ui_reaches_the_definition_of_done(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p3_architecture(project_root)

    _walk_p3_from_architecture(project_root)
    _finish_p4_planning(project_root)
    _finish_p5_sprint(project_root)
    _finish_p6_qa(project_root)

    assert json.loads(run_ccpr(project_root, "status", "--json").stdout)["next_action"]["type"] == "dod_due"
    closed = run_ccpr(project_root, "gate", "--non-interactive", "--json")
    assert closed.returncode == 0, closed.stdout
    assert json.loads(closed.stdout)["verdict"] == "passed"


def test_software_project_p3_no_ui_project_passes_ux_with_not_applicable_sections(tmp_path):
    # The gate only checks headings: this proves the no-ui path passes, not that a wrong
    # no-ui decision is caught -- that is the konzeptor review's job.
    project_root = _make_real_project(tmp_path)
    _walk_into_p3_ux(project_root)

    _finish_p3_ux(project_root, _write_no_ux)
    _finish_p3_security(project_root)
    _finish_p4_planning(project_root)
    _finish_p5_sprint(project_root)
    _finish_p6_qa(project_root)

    assert json.loads(run_ccpr(project_root, "status", "--json").stdout)["next_action"]["type"] == "dod_due"


def test_software_project_p3_architecture_gate_fails_when_a_section_is_missing(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p3_architecture(project_root)
    _write_architecture(project_root, [s for s in ARCHITECTURE_SECTIONS if s != "Test Strategy"])
    _steps_done(project_root, P3_ARCHITECTURE_STEPS)

    _assert_gate_fails_on_missing_section(project_root, "Test Strategy", _judge_p3_architecture)


def test_software_project_p3_architecture_gate_fails_when_the_stack_sheet_lacks_a_section(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p3_architecture(project_root)
    _write_architecture(project_root, stack_sections=["Facts"])
    _steps_done(project_root, P3_ARCHITECTURE_STEPS)

    _assert_gate_fails_on_missing_section(project_root, "Agent Rules", _judge_p3_architecture)


def test_software_project_p3_architecture_gate_fails_when_there_is_no_stack_sheet(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p3_architecture(project_root)
    _write_architecture(project_root, stack_sections=None)
    _steps_done(project_root, P3_ARCHITECTURE_STEPS)

    gate = _judge_p3_architecture(project_root)

    assert gate.returncode == 1
    failing = [c["id"] for c in json.loads(gate.stdout)["criteria"] if c["status"] == "fail"]
    assert failing == ["exit[3]"]


def test_software_project_p3_architecture_specializes_the_agents_after_the_infrastructure(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p3_architecture(project_root)
    _steps_done(project_root, ["architecture", "infrastructure"])

    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)["next_action"]
    assert status["steps"] == ["specialize/facts"]
    assert status["agents"] == {"specialize/facts": "system-architekt"}
    assert run_ccpr(project_root, "step", "done", "specialize/facts").returncode == 0
    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)["next_action"]
    assert status["agents"] == {"specialize/apply": "orchestrator"}


def test_software_project_p3_architecture_stack_memory_confirmation_is_left_to_the_human(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p3_architecture(project_root)
    _write_architecture(project_root)
    _steps_done(project_root, P3_ARCHITECTURE_STEPS)

    report = json.loads(run_ccpr(project_root, "gate", "--non-interactive", "--json").stdout)

    by_id = {c["id"]: c for c in report["criteria"]}
    assert by_id["exit[3]"]["status"] == "pass"
    assert by_id["exit[4]"]["type"] == "manual"
    assert by_id["exit[4]"]["judge"] is None
    assert by_id["exit[4]"]["status"] == "pending"


def test_software_project_p3_ux_gate_fails_when_a_section_is_missing(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p3_ux(project_root)
    _write_ux(project_root, [s for s in UX_SECTIONS if s != "Dark Mode"])
    _steps_done(project_root, P3_UX_STEPS)

    _assert_gate_fails_on_missing_section(project_root, "Dark Mode")


def test_software_project_p3_security_gate_fails_when_a_section_is_missing(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p3_security(project_root)
    _write_security(project_root, [s for s in SECURITY_SECTIONS if s != "Accepted Risks"])
    _steps_done(project_root, P3_SECURITY_STEPS)

    _assert_gate_fails_on_missing_section(project_root, "Accepted Risks")


def test_software_project_p3_architecture_review_is_by_senior_developer(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p3_architecture(project_root)
    _write_architecture(project_root)
    _steps_done(project_root, P3_ARCHITECTURE_STEPS)

    _assert_pending_judges(project_root, "senior-developer")


def test_software_project_p3_ux_review_is_by_konzeptor(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p3_ux(project_root)
    _write_ux(project_root)
    _steps_done(project_root, P3_UX_STEPS)

    _assert_pending_judges(project_root, "konzeptor")


def test_software_project_p3_security_gate_fails_when_threat_coverage_is_missing(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p3_security(project_root)
    _write_security(project_root, [s for s in SECURITY_SECTIONS if s != "Threat Coverage"])
    _steps_done(project_root, P3_SECURITY_STEPS)

    _assert_gate_fails_on_missing_section(project_root, "Threat Coverage")


def test_software_project_p3_security_review_is_by_system_architekt(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p3_security(project_root)
    _write_security(project_root)
    _steps_done(project_root, P3_SECURITY_STEPS)

    _assert_pending_judges(project_root, "system-architekt")


# --- P4: planning ---------------------------------------------------------

PLAN = "docs/project/plan.md"
PLAN_SECTIONS = ["Backlog", "Order", "Setup", "Plan Decision", "Open Questions"]
P4_STEPS = ["backlog", "setup", "create-items", "retro/reflect"]


RETRO_SECTIONS = ["What happened", "Went well", "Went wrong", "Instincts", "Proposals"]


def _retro_path(status):
    return f"docs/retros/{status['run']}-{status['phase']}-{status['iteration']}.md"


def _write_retro(project_root):
    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    _write_document(project_root, _retro_path(status), f"Retro: {status['run']}", RETRO_SECTIONS)


def _write_plan(project_root, sections=PLAN_SECTIONS):
    _write_document(project_root, PLAN, "Plan", sections)


def _bound_epic(project_root):
    return json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"][0]["work_item"]


def _add_story(project_root, title, milestone="v1.0 MVP"):
    milestone_args = ["--milestone", milestone] if milestone else []
    result = run_ccpr(
        project_root, "item", "add", "--type", "story", "--title", title, "--priority", "high",
        "--parent", _bound_epic(project_root), *milestone_args, "--json",
    )
    assert result.returncode == 0, result.stderr


def _judge_p4(project_root):
    return run_ccpr(project_root, "gate", "--judge", "exit[4]=pass", "--judge", "exit[5]=pass", "--non-interactive", "--json")


def _walk_into_p4(project_root):
    _walk_into_p3_architecture(project_root)
    _walk_p3_from_architecture(project_root)


def _finish_p4_planning(project_root):
    _write_plan(project_root)
    _write_retro(project_root)
    _add_story(project_root, "Login")
    _steps_done(project_root, P4_STEPS)
    assert _judge_p4(project_root).returncode == 0


def test_software_project_p4_full_flow_reaches_the_definition_of_done(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p4(project_root)

    _write_plan(project_root)
    _write_retro(project_root)
    _add_story(project_root, "Login")
    _add_story(project_root, "Logout")
    _steps_done(project_root, P4_STEPS)
    gate = _judge_p4(project_root)

    assert gate.returncode == 0, gate.stdout
    assert json.loads(gate.stdout)["verdict"] == "passed"
    assert _phase_of(project_root) == "p5-sprint"


def test_software_project_p4_gate_fails_when_an_epic_item_has_no_milestone(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p4(project_root)
    _write_plan(project_root)
    _write_retro(project_root)
    _add_story(project_root, "Login")
    _add_story(project_root, "Logout", milestone=None)
    _steps_done(project_root, P4_STEPS)

    gate = _judge_p4(project_root)

    assert gate.returncode == 1
    report = json.loads(gate.stdout)
    failing = [c for c in report["criteria"] if c["status"] == "fail"]
    assert [c["type"] for c in failing] == ["workitems"]
    assert "milestone" in failing[0]["detail"].lower()


def test_software_project_p4_gate_fails_when_the_tests_command_fails(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p4(project_root)
    _write_plan(project_root)
    _write_retro(project_root)
    _add_story(project_root, "Login")
    _steps_done(project_root, P4_STEPS)
    config = project_root / "ccpr.config.yml"
    config.write_text(config.read_text().replace('tests: "true"', 'tests: "false"'), encoding="utf-8")
    assert 'tests: "false"' in config.read_text()

    gate = _judge_p4(project_root)

    assert gate.returncode == 1
    failing = [c for c in json.loads(gate.stdout)["criteria"] if c["status"] == "fail"]
    assert [c["type"] for c in failing] == ["command"]


def test_software_project_p4_gate_fails_when_a_plan_section_is_missing(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p4(project_root)
    _write_plan(project_root, [s for s in PLAN_SECTIONS if s != "Plan Decision"])
    _write_retro(project_root)
    _add_story(project_root, "Login")
    _steps_done(project_root, P4_STEPS)

    gate = _judge_p4(project_root)

    assert gate.returncode == 1
    artifact = [c for c in json.loads(gate.stdout)["criteria"] if c["type"] == "artifact"][0]
    assert artifact["status"] == "fail"
    assert "Plan Decision" in artifact["detail"]


def test_software_project_p4_review_is_by_system_architekt_and_manual_has_no_agent_judge(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p4(project_root)
    _write_plan(project_root)
    _write_retro(project_root)
    _add_story(project_root, "Login")
    _steps_done(project_root, P4_STEPS)

    report = json.loads(run_ccpr(project_root, "gate", "--non-interactive", "--json").stdout)

    by_type = {c["type"]: c for c in report["criteria"]}
    assert by_type["workitems"]["status"] == "pass"
    assert by_type["command"]["status"] == "pass"
    assert [c["status"] for c in report["criteria"] if c["type"] == "artifact"] == ["pass", "pass"]
    assert by_type["review"]["judge"] == "system-architekt"
    assert by_type["review"]["status"] == "pending"
    assert by_type["manual"]["judge"] is None
    assert by_type["manual"]["status"] == "pending"


def test_software_project_p4_gate_reports_a_config_without_a_tests_command_clearly(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p4(project_root)
    _write_plan(project_root)
    _write_retro(project_root)
    _add_story(project_root, "Login")
    _steps_done(project_root, P4_STEPS)
    config = project_root / "ccpr.config.yml"
    config.write_text(config.read_text().replace('commands:\n  tests: "true"\n', ""), encoding="utf-8")
    assert "commands" not in config.read_text()

    gate = _judge_p4(project_root)

    assert gate.returncode != 0
    report = json.loads(gate.stdout)
    assert report["verdict"] != "passed"
    command = [c for c in report["criteria"] if c["type"] == "command"][0]
    assert command["status"] in ("fail", "error")
    assert "tests" in command["detail"]


def test_p4_step_prompts_carry_the_rules_the_engine_cannot_check():
    # Prose rules with no mechanical check: the gate runs commands without a shell,
    # devops must not sweep unrelated files into its commit, and the config answers
    # are built from `ccpr config show --json`, not retyped.
    setup = (REPO_ROOT / "phases/p4-planning/setup.md").read_text(encoding="utf-8")
    create_items = (REPO_ROOT / "phases/p4-planning/create-items.md").read_text(encoding="utf-8")

    assert "without a shell" in setup
    assert "git add <paths>" in setup
    assert "never `git add -A`" in setup
    assert "exits 5" in setup
    assert "without a shell" in create_items
    assert "exists: false" in create_items
    assert "config show --json" in create_items
    assert "ccpr item set" in create_items


# --- P5: sprint -----------------------------------------------------------

SPRINT = "docs/project/sprint.md"
SPRINT_SECTIONS = ["Sprint Goal", "Proposal", "Items", "Implementation", "Review", "Sprint Decision", "Open Questions"]
P5_STEPS = ["plan", "start", "build", "close-stories", "retro/reflect", "holistic-review/review"]


def _write_sprint(project_root, sections=SPRINT_SECTIONS):
    _write_document(project_root, SPRINT, "Sprint", sections)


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
    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=project_root, capture_output=True, text=True, check=True
    ).stdout.strip()
    path = project_root / f"docs/reviews/{status['run']}-{status['phase']}-{status['iteration']}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    sections = "\n\n".join(f"### {s}\n\ncontent." for s in ("Critical", "Important", "Notes", "Verdict"))
    path.write_text(
        f"---\nbase_commit: {status['iteration_base']}\nreviewed_head: {head}\nverdict: passed\n---\n{sections}\n",
        encoding="utf-8",
    )


def _prepare_p5_gate(project_root, item_state="done"):
    _write_sprint(project_root)
    _start_sprint_with_item(project_root, item_state)
    _steps_done(project_root, P5_STEPS)
    _write_retro(project_root)
    _write_holistic_report(project_root)


def _judge_p5(project_root):
    return run_ccpr(project_root, "gate", "--judge", "exit[6]=pass", "--judge", "exit[7]=pass", "--judge", "exit[8]=pass", "--non-interactive", "--json")


def _walk_into_p5(project_root):
    _walk_into_p4(project_root)
    _finish_p4_planning(project_root)
    assert _phase_of(project_root) == "p5-sprint"


def _finish_p5_sprint(project_root):
    _prepare_p5_gate(project_root)
    assert _judge_p5(project_root).returncode == 0
    decision = json.loads(run_ccpr(project_root, "status", "--json").stdout)["decisions_open"][0]
    assert run_ccpr(project_root, "decide", decision, "phase-complete").returncode == 0


def test_software_project_p5_sprint_full_flow_reaches_the_definition_of_done(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p5(project_root)

    _prepare_p5_gate(project_root)
    gate = _judge_p5(project_root)

    assert gate.returncode == 0, gate.stdout
    assert json.loads(gate.stdout)["verdict"] == "passed"
    decision = json.loads(run_ccpr(project_root, "status", "--json").stdout)["decisions_open"][0]
    assert run_ccpr(project_root, "decide", decision, "phase-complete").returncode == 0
    assert _phase_of(project_root) == "p6-qa"


def test_software_project_p5_gate_fails_when_a_sprint_item_is_still_open(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p5(project_root)
    _prepare_p5_gate(project_root, item_state="in-progress")

    gate = _judge_p5(project_root)

    assert gate.returncode == 1
    failing = [c for c in json.loads(gate.stdout)["criteria"] if c["status"] == "fail"]
    assert [c["id"] for c in failing] == ["exit[2]"]


def test_software_project_p5_gate_fails_when_no_sprint_was_planned(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p5(project_root)
    _write_sprint(project_root)
    _steps_done(project_root, P5_STEPS)
    _write_retro(project_root)
    _write_holistic_report(project_root)

    gate = _judge_p5(project_root)

    assert gate.returncode == 1
    failing = [c["id"] for c in json.loads(gate.stdout)["criteria"] if c["status"] == "fail"]
    assert "exit[1]" in failing


def test_software_project_p5_gate_fails_when_the_holistic_report_is_stale(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p5(project_root)
    _prepare_p5_gate(project_root)
    (project_root / "later.txt").write_text("work after the review\n", encoding="utf-8")
    subprocess.run(["git", "add", "later.txt"], cwd=project_root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "later work"], cwd=project_root, check=True)

    gate = _judge_p5(project_root)

    assert gate.returncode == 1
    failing = [c["id"] for c in json.loads(gate.stdout)["criteria"] if c["status"] == "fail"]
    assert failing == ["exit[5]"]


def test_software_project_p5_gate_fails_when_a_sprint_section_is_missing(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p5(project_root)
    _prepare_p5_gate(project_root)
    _write_sprint(project_root, [s for s in SPRINT_SECTIONS if s != "Sprint Decision"])

    gate = _judge_p5(project_root)

    assert gate.returncode == 1
    artifact = [c for c in json.loads(gate.stdout)["criteria"] if c["id"] == "exit[0]"][0]
    assert artifact["status"] == "fail"
    assert "Sprint Decision" in artifact["detail"]


def test_software_project_p5_review_is_by_code_reviewer_and_qa_tester_and_nothing_is_left_to_the_human(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p5(project_root)
    _prepare_p5_gate(project_root)

    report = json.loads(run_ccpr(project_root, "gate", "--non-interactive", "--json").stdout)

    by_id = {c["id"]: c for c in report["criteria"]}
    assert [by_id[f"exit[{i}]"]["status"] for i in range(6)] == ["pass"] * 6
    assert by_id["exit[6]"]["judge"] == "code-reviewer"
    assert by_id["exit[7]"]["judge"] == "qa-tester"
    assert by_id["exit[8]"]["judge"] == "code-reviewer"  # the constitution check
    assert "exit[9]" not in by_id
    assert all(by_id[f"exit[{i}]"]["status"] == "pending" for i in (6, 7, 8))


def test_software_project_p5_gate_fails_without_a_retro_file(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p5(project_root)
    _prepare_p5_gate(project_root)
    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    (project_root / _retro_path(status)).unlink()

    gate = _judge_p5(project_root)

    assert gate.returncode == 1
    assert [c["id"] for c in json.loads(gate.stdout)["criteria"] if c["status"] == "fail"] == ["exit[4]"]


def test_software_project_p5_gate_fails_when_only_the_planning_phases_retro_exists(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p5(project_root)
    _prepare_p5_gate(project_root)
    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    # p4-planning's report stays on disk; p5's own is gone.
    (project_root / _retro_path(status)).unlink()

    gate = _judge_p5(project_root)

    assert gate.returncode == 1
    assert [c["id"] for c in json.loads(gate.stdout)["criteria"] if c["status"] == "fail"] == ["exit[4]"]


def test_software_project_p5_gate_fails_when_the_retro_lacks_its_instincts_section(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p5(project_root)
    _prepare_p5_gate(project_root)
    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    _write_document(
        project_root, _retro_path(status), "Retro", [s for s in RETRO_SECTIONS if s != "Instincts"]
    )

    gate = _judge_p5(project_root)

    assert gate.returncode == 1
    failing = [c for c in json.loads(gate.stdout)["criteria"] if c["status"] == "fail"]
    assert [c["id"] for c in failing] == ["exit[4]"]
    assert "Instincts" in failing[0]["detail"]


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


def test_software_project_p5_sprint_start_still_returns_the_sprint_after_the_gate_passed(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p5(project_root)
    _prepare_p5_gate(project_root)
    sprint = json.loads(run_ccpr(project_root, "sprint", "list", "--json").stdout)[0]["name"]
    assert _judge_p5(project_root).returncode == 0

    again = run_ccpr(project_root, "sprint", "start", "--json")

    assert again.returncode == 0, again.stderr
    assert json.loads(again.stdout)["sprint"] == sprint


def test_shipped_software_project_recipe_resolves_with_p5_sprint_and_its_step_refs():
    # `ccpr check` resolves the recipe, the p5-sprint phase and its step refs.
    check = subprocess.run(
        [sys.executable, str(REPO_ROOT / "bin" / "ccpr"), "check"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert check.returncode == 0, check.stdout + check.stderr


def test_p5_step_prompts_carry_the_rules_the_engine_cannot_check():
    start = (REPO_ROOT / "phases/p5-sprint/start.md").read_text(encoding="utf-8")
    close = (REPO_ROOT / "phases/p5-sprint/close-stories.md").read_text(encoding="utf-8")
    build = " ".join((REPO_ROOT / "phases/p5-sprint/build.md").read_text(encoding="utf-8").split())
    plan = (REPO_ROOT / "phases/p5-sprint/plan.md").read_text(encoding="utf-8")

    assert "ccpr sprint start" in start
    assert "--state ready" in start and "--depends-on" in start
    assert "--clear-sprint" in close
    assert "--state done" not in close, "done comes from `ccpr item accept` during build"
    assert "depends_on" in plan and "Open Questions" in plan
    # the rules that keep the engine's commits on main and the worktree's state copy unused
    assert "integration branch (usually `main`)" in build
    assert "subagents never run `ccpr`" in build
    assert "git diff --name-only <integration-branch>...item/<id>" in build and "protected-path check" in build
    assert "finds the project root from its own location" in build
    assert "Before each item" in build and "needs a human" in build and "Never repair" in build
    assert "apart from `.claude/agent-memory/`" in build
    assert "stop the whole step" in build and "failed `ccpr` write" in build
    assert "separate rejection counter" in build and "is not reset by a rejection" in build
    assert 'git merge --no-ff -m "' in build and "git worktree remove --force" in build
    assert "One item per session" in build and "no item was built" in build
    assert "item/<id>" in build
    assert "must never be used" in build
    assert "ccpr sprint next-item" in build
    assert "ccpr item resolve <id>" in build and "ccpr item accept <id>" in build
    assert "ccpr item reject <id>" in build and "ccpr item ask <id>" in build
    assert "git add <paths>" in build
    assert "at most 3" in build


def test_the_implement_and_review_steps_are_gone_and_build_is_the_one_unattended_step():
    phase = REPO_ROOT / "phases" / "p5-sprint"
    assert not (phase / "implement.md").exists() and not (phase / "review.md").exists()
    unattended = []
    for path in sorted((REPO_ROOT / "phases").glob("*/*.md")):
        text = path.read_text(encoding="utf-8")
        if text.startswith("---\n") and "unattended: true" in text.split("\n---", 1)[0]:
            unattended.append(f"{path.parent.name}/{path.name}")
    assert unattended == ["p5-sprint/build.md"]


def test_software_project_p5_next_iteration_starts_a_new_sprint_with_its_own_report(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p5(project_root)
    _prepare_p5_gate(project_root)
    first = json.loads(run_ccpr(project_root, "sprint", "list", "--json").stdout)[0]["name"]
    assert _judge_p5(project_root).returncode == 0
    before = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    assert run_ccpr(project_root, "decide", before["decisions_open"][0], "next-iteration").returncode == 0

    second = run_ccpr(project_root, "sprint", "start", "--json")

    assert second.returncode == 0, second.stderr
    assert json.loads(second.stdout)["sprint"] != first
    after = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    assert after["phase"] == "p5-sprint"
    assert after["iteration"] == before["iteration"] + 1
    assert after["iteration_base"] != before["iteration_base"]
    old_report = project_root / f"docs/reviews/{before['run']}-p5-sprint-{before['iteration']}.md"
    assert old_report.is_file()
    _steps_done(project_root, P5_STEPS)
    gate = json.loads(run_ccpr(project_root, "gate", "--non-interactive", "--json").stdout)
    holistic = [c for c in gate["criteria"] if c["id"] == "exit[5]"][0]
    assert holistic["status"] == "fail"
    assert f"{before['run']}-p5-sprint-{after['iteration']}.md" in holistic["detail"]


# --- P6: quality assurance -----------------------------------------------

QA = "docs/project/qa.md"
QA_SECTIONS = ["Test Plan", "Results", "Findings", "Fixes", "QA Decision", "Open Questions"]
P6_STEPS = ["plan", "test", "triage", "fix", "close-fixes", "retro/reflect", "holistic-review/review"]


def _write_qa(project_root, sections=QA_SECTIONS):
    _write_document(project_root, QA, "QA", sections)


def _judge_p6(project_root):
    return run_ccpr(
        project_root, "gate", "--judge", "exit[5]=pass", "--judge", "exit[6]=pass", "--judge", "exit[7]=pass",
        "--judge", "exit[8]=pass", "--non-interactive", "--json",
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


def test_software_project_p6_full_flow_reaches_the_definition_of_done(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p6(project_root)

    _prepare_p6_gate(project_root)
    gate = _judge_p6(project_root)

    assert gate.returncode == 0, gate.stdout
    assert json.loads(gate.stdout)["verdict"] == "passed"
    assert json.loads(run_ccpr(project_root, "status", "--json").stdout)["next_action"]["type"] == "dod_due"


def test_software_project_p6_gate_fails_while_an_epic_item_is_still_open(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p6(project_root)
    _prepare_p6_gate(project_root)
    bug = run_ccpr(
        project_root, "item", "add", "--type", "bug", "--title", "Crash on login", "--priority", "high",
        "--parent", _bound_epic(project_root), "--json",
    )
    assert bug.returncode == 0, bug.stderr

    gate = _judge_p6(project_root)

    assert gate.returncode == 1
    failing = [c for c in json.loads(gate.stdout)["criteria"] if c["status"] == "fail"]
    assert [c["id"] for c in failing] == ["exit[2]"]
    assert "Crash on login" in failing[0]["detail"]


def test_software_project_p6_a_bug_moved_out_of_the_epic_no_longer_blocks(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p6(project_root)
    _prepare_p6_gate(project_root)
    bug = json.loads(
        run_ccpr(
            project_root, "item", "add", "--type", "bug", "--title", "Typo in footer", "--priority", "low",
            "--parent", _bound_epic(project_root), "--json",
        ).stdout
    )
    bug_id = bug["fields"]["id"]
    assert run_ccpr(project_root, "item", "set", bug_id, "--clear-parent").returncode == 0

    gate = _judge_p6(project_root)

    assert gate.returncode == 0, gate.stdout


def test_software_project_p6_a_blocking_bug_set_to_done_lets_epic_done_pass(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p6(project_root)
    _prepare_p6_gate(project_root)
    bug = json.loads(
        run_ccpr(
            project_root, "item", "add", "--type", "bug", "--title", "Crash on login", "--priority", "high",
            "--parent", _bound_epic(project_root), "--json",
        ).stdout
    )
    assert _judge_p6(project_root).returncode == 1
    assert run_ccpr(project_root, "item", "set", bug["fields"]["id"], "--state", "done").returncode == 0

    gate = _judge_p6(project_root)

    assert gate.returncode == 0, gate.stdout


def test_software_project_p6_gate_fails_when_a_qa_section_is_missing(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p6(project_root)
    _prepare_p6_gate(project_root)
    _write_qa(project_root, [s for s in QA_SECTIONS if s != "QA Decision"])

    gate = _judge_p6(project_root)

    assert gate.returncode == 1
    artifact = [c for c in json.loads(gate.stdout)["criteria"] if c["id"] == "exit[0]"][0]
    assert artifact["status"] == "fail"
    assert "QA Decision" in artifact["detail"]


def test_software_project_p6_gate_fails_when_the_holistic_report_is_stale(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p6(project_root)
    _prepare_p6_gate(project_root)
    (project_root / "later.txt").write_text("work after the review\n", encoding="utf-8")
    subprocess.run(["git", "add", "later.txt"], cwd=project_root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "later work"], cwd=project_root, check=True)

    gate = _judge_p6(project_root)

    assert gate.returncode == 1
    assert [c["id"] for c in json.loads(gate.stdout)["criteria"] if c["status"] == "fail"] == ["exit[4]"]


def test_software_project_p6_judges_are_fresh_code_reviewer_and_qa_tester_and_the_human(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p6(project_root)
    _prepare_p6_gate(project_root)

    report = json.loads(run_ccpr(project_root, "gate", "--non-interactive", "--json").stdout)

    by_id = {c["id"]: c for c in report["criteria"]}
    assert [by_id[f"exit[{i}]"]["status"] for i in range(5)] == ["pass"] * 5
    assert by_id["exit[5]"]["judge"] == "code-reviewer"
    assert by_id["exit[6]"]["judge"] == "qa-tester"
    assert by_id["exit[7]"]["judge"] is None
    assert by_id["exit[8]"]["judge"] == "code-reviewer"  # the constitution check
    assert all(by_id[f"exit[{i}]"]["status"] == "pending" for i in (5, 6, 7, 8))


def test_software_project_p6_gate_fails_without_a_retro_file(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p6(project_root)
    _prepare_p6_gate(project_root)
    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    (project_root / _retro_path(status)).unlink()

    gate = _judge_p6(project_root)

    assert gate.returncode == 1
    assert [c["id"] for c in json.loads(gate.stdout)["criteria"] if c["status"] == "fail"] == ["exit[3]"]


def _steps_of(phase_id):
    manifest = REPO_ROOT / "phases" / phase_id / "manifest.md"
    return yaml.safe_load(extract_frontmatter(manifest.read_text(encoding="utf-8")).text)["steps"]


def test_the_retro_is_the_last_step_of_p4_and_lands_before_the_holistic_review_in_p5_and_p6():
    # The instinct commits touch files outside `.ccpr-state/`, so they must come
    # before the holistic review or its report is stale.
    assert _steps_of("p4-planning")[-1] == "retro/reflect"
    for phase_id in ("p5-sprint", "p6-qa"):
        steps = _steps_of(phase_id)
        assert steps.index("retro/reflect") + 1 == steps.index("holistic-review/review")


def test_p6_step_prompts_carry_the_rules_the_engine_cannot_check():
    plan = (REPO_ROOT / "phases/p6-qa/plan.md").read_text(encoding="utf-8")
    triage = (REPO_ROOT / "phases/p6-qa/triage.md").read_text(encoding="utf-8")
    fix = (REPO_ROOT / "phases/p6-qa/fix.md").read_text(encoding="utf-8")

    assert "every control" in plan
    assert "--type bug" in triage
    assert "--clear-parent" in triage
    assert "git add <paths>" in fix
    assert "You cannot change work items" in fix
    assert "--state done" not in fix
    assert "close-fixes" in fix
    assert "`## Results`" in fix
    test = (REPO_ROOT / "phases/p6-qa/test.md").read_text(encoding="utf-8")
    assert "close-fixes" in test
    close = (REPO_ROOT / "phases/p6-qa/close-fixes.md").read_text(encoding="utf-8")
    assert "--state done" in close
    assert "ccpr item list --epic" in close
