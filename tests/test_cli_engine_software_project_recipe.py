"""End-to-end: resolve and walk the real, shipped `software-project`
recipe (currently only its `p0-discovery` phase) through the real
`bin/ccpr` entry point as a subprocess.

Like `test_cli_engine_bugfix_recipe.py`, the `.ccpr/` layout copies this
repo's own `agents/`, `recipes/` and `phases/` directories, so a
regression in the shipped files themselves fails these tests.
"""

import json

from _cli_engine_test_helpers import REPO_ROOT, make_project, run_ccpr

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


def test_software_project_go_outcome_reaches_the_dod_and_closes(tmp_path):
    project_root = _make_real_project(tmp_path)
    _start(project_root)

    _write_discovery(project_root)
    _do_all_steps(project_root)
    assert run_ccpr(project_root, "outcome", "go").returncode == 0

    gate = _judge_p0(project_root)
    assert gate.returncode == 0
    assert json.loads(gate.stdout)["verdict"] == "passed"

    status = run_ccpr(project_root, "status", "--json")
    assert json.loads(status.stdout)["next_action"]["type"] == "dod_due"

    closed = run_ccpr(project_root, "gate", "--non-interactive", "--json")
    assert closed.returncode == 0
    assert json.loads(closed.stdout)["verdict"] == "passed"
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []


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
