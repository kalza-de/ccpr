"""The shipped `software-project` phases' gate wiring, checked at unit level.

The engine's criterion evaluators have their own tests in
`test_engine_gate.py`. What only the shipped files decide is *which* sections a
phase's document must have, which judge a phase names, which work-item check or
command it declares, and how its steps are ordered. These tests read the real
`phases/*/manifest.md` through the real resolver and run the real evaluator over
the shipped artifact criteria, without a subprocess or a full recipe walk.

The recipe walk itself (`test_cli_engine_software_project_recipe.py`) keeps the
cases that only exist in the interplay.
"""

from ccpr.paths import data_root

import pytest

from _engine_test_helpers import commit_all, evaluate_report, init_repo, make_resolution
from ccpr.engine import gitops, runs
from ccpr.resolver import resolve
from ccpr.schema.criteria import ArtifactCriterion, SprintBranchCriterion


RETRO_PATH = "docs/retros/{run}-{phase}-{iteration}.md"
REVIEW_PATH = "docs/reviews/{run}-{phase}-{iteration}.md"


@pytest.fixture(scope="module")
def shipped_phases():
    resolution = resolve(data_root())
    assert not resolution.errors
    entries = resolution.recipe("software-project").phases
    return {entry.use: entry for entry in entries}


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


@pytest.fixture
def ccpr_root(tmp_path):
    root = init_repo(tmp_path / "ccpr")
    (root / "README.md").write_text("ccpr\n")
    commit_all(root, "ccpr base")
    return root


class _Gate:
    """Runs the shipped artifact criteria of one phase against a project."""

    def __init__(self, phase_id, manifest, project, ccpr_root):
        self.project = project
        self.artifacts = [c for c in manifest.exit if isinstance(c, ArtifactCriterion)]
        self.resolution = make_resolution("pb", [phase_id], exit_criteria={phase_id: self.artifacts})
        state = runs.start(self.resolution, "pb", project)
        self.run = state.run
        self.iteration = state.iteration
        self.phase_id = phase_id

    def criterion(self, path):
        (criterion,) = [c for c in self.artifacts if c.path == path]
        return criterion

    def write(self, path, sections, front_matter="", phase=None):
        full = self.project / path.format(run=self.run, phase=phase or self.phase_id, iteration=self.iteration)
        full.parent.mkdir(parents=True, exist_ok=True)
        body = "\n\n".join(f"## {section}\n\ncontent." for section in sections)
        full.write_text(f"{front_matter}# Document\n\n{body}\n", encoding="utf-8")

    def result(self, path):
        report = evaluate_report(self.resolution, self.project, self.run, None)
        return report.criteria[self.artifacts.index(self.criterion(path))]


def _gate(shipped_phases, phase_id, project, ccpr_root):
    return _Gate(phase_id, shipped_phases[phase_id].manifest, project, ccpr_root)


MISSING_SECTION_CASES = [
    ("p0-discovery", "docs/project/discovery.md", "Alternatives"),
    ("p0-discovery", "docs/project/discovery.md", "Decision"),
    ("p1-concept", "docs/project/concept.md", "Scope Decision"),
    ("p2-validation", "docs/project/validation.md", "Evidence"),
    ("p3-architecture", "docs/project/architecture.md", "Test Strategy"),
    ("p3-architecture", "docs/project/stack.md", "Agent Rules"),
    ("p3-ux", "docs/project/ux.md", "Dark Mode"),
    ("p3-security", "docs/project/security.md", "Accepted Risks"),
    ("p3-security", "docs/project/security.md", "Threat Coverage"),
    ("p4-planning", "docs/project/plan.md", "Plan Decision"),
    ("p4-planning", RETRO_PATH, "Instincts"),
    ("p5-sprint", "docs/project/sprint.md", "Sprint Decision"),
    ("p5-sprint", RETRO_PATH, "Instincts"),
    ("p6-qa", "docs/project/qa.md", "QA Decision"),
    ("p6-qa", RETRO_PATH, "Instincts"),
]


@pytest.mark.parametrize(("phase_id", "path", "section"), MISSING_SECTION_CASES)
def test_the_shipped_gate_fails_naming_a_section_its_document_lacks(
    shipped_phases, project, ccpr_root, phase_id, path, section
):
    gate = _gate(shipped_phases, phase_id, project, ccpr_root)
    declared = gate.criterion(path).sections
    gate.write(path, declared)
    assert gate.result(path).status == "pass"

    gate.write(path, [s for s in declared if s != section])

    result = gate.result(path)
    assert result.status == "fail"
    assert section in result.detail


DOCUMENT_CASES = sorted({(phase_id, path) for phase_id, path, _section in MISSING_SECTION_CASES})


@pytest.mark.parametrize(("phase_id", "path"), DOCUMENT_CASES)
def test_the_shipped_gate_fails_while_a_required_document_does_not_exist(
    shipped_phases, project, ccpr_root, phase_id, path
):
    gate = _gate(shipped_phases, phase_id, project, ccpr_root)

    result = gate.result(path)

    assert result.status == "fail"
    assert "file not found" in result.detail


@pytest.mark.parametrize("phase_id", ["p5-sprint", "p6-qa"])
def test_the_shipped_gate_does_not_accept_the_retro_of_another_phase(shipped_phases, project, ccpr_root, phase_id):
    gate = _gate(shipped_phases, phase_id, project, ccpr_root)
    retro = gate.criterion(RETRO_PATH)
    gate.write(RETRO_PATH, retro.sections, phase="p4-planning")

    result = gate.result(RETRO_PATH)

    assert result.status == "fail"
    assert "file not found" in result.detail


@pytest.mark.parametrize("phase_id", ["p5-sprint", "p6-qa"])
def test_the_shipped_holistic_report_is_stale_once_other_work_is_committed(
    shipped_phases, project, ccpr_root, phase_id
):
    gate = _gate(shipped_phases, phase_id, project, ccpr_root)
    declared = gate.criterion(REVIEW_PATH).sections
    reviewed_head = gitops.rev_parse_head(project)
    gate.write(REVIEW_PATH, declared, front_matter=f"---\nreviewed_head: {reviewed_head}\n---\n")
    assert gate.result(REVIEW_PATH).status == "pass"

    (project / "later.txt").write_text("work after the review\n")
    commit_all(project, "later work")

    result = gate.result(REVIEW_PATH)

    assert result.status == "fail"
    assert "stale review" in result.detail


def _judges(entry):
    return [(c.type, getattr(c, "by", None)) for c in entry.manifest.exit if c.type in ("review", "manual")]


EXPECTED_JUDGES = {
    "p0-discovery": [("review", "business-analyst"), ("manual", None)],
    "p1-concept": [("review", "system-architekt"), ("manual", None)],
    "p2-validation": [("review", "konzeptor"), ("manual", None)],
    "p3-architecture": [
        ("review", "senior-developer"),
        ("manual", None),
        ("manual", None),
        ("review", "senior-developer"),
    ],
    "p3-ux": [("review", "konzeptor"), ("manual", None)],
    "p3-security": [("review", "system-architekt"), ("manual", None)],
    "p4-planning": [("review", "system-architekt"), ("manual", None)],
    "p5-sprint": [("review", "code-reviewer"), ("review", "qa-tester"), ("review", "code-reviewer")],
    "p6-qa": [
        ("review", "code-reviewer"),
        ("review", "qa-tester"),
        ("manual", None),
        ("review", "code-reviewer"),
    ],
}


@pytest.mark.parametrize("phase_id", sorted(EXPECTED_JUDGES))
def test_each_shipped_phase_names_its_judges_and_leaves_the_manual_criteria_to_the_human(shipped_phases, phase_id):
    entry = shipped_phases[phase_id]

    assert _judges(entry) == EXPECTED_JUDGES[phase_id]
    assert entry.gate_by is None


@pytest.mark.parametrize(
    ("phase_id", "expected"),
    [
        ("p1-concept", [("workitems", "milestone-exists"), ("workitems", "epic-bound")]),
        ("p4-planning", [("workitems", "epic-planned"), ("command", "tests")]),
        ("p5-sprint", [("workitems", "sprint-planned"), ("workitems", "sprint-done"), ("command", "tests")]),
        ("p6-qa", [("command", "tests"), ("workitems", "epic-done")]),
    ],
)
def test_each_shipped_phase_declares_its_work_item_and_command_checks(shipped_phases, phase_id, expected):
    declared = [
        (c.type, getattr(c, "check", None) if c.type == "workitems" else c.run)
        for c in shipped_phases[phase_id].manifest.exit
        if c.type in ("workitems", "command")
    ]

    assert declared == expected


def test_the_architecture_phase_specializes_the_agents_after_the_infrastructure(shipped_phases):
    steps = [(step.id, step.agent) for step in shipped_phases["p3-architecture"].steps]

    assert steps == [
        ("architecture", "system-architekt"),
        ("infrastructure", "devops"),
        ("specialize/ask", "orchestrator"),
        ("specialize/facts", "system-architekt"),
        ("specialize/apply", "orchestrator"),
    ]


def test_the_sprint_gate_ends_with_the_sprint_branch_check_so_the_other_ids_stay_put(shipped_phases):
    exit_criteria = shipped_phases["p5-sprint"].manifest.exit

    assert exit_criteria[-1] == SprintBranchCriterion(type="sprint-branch")
    assert [c.type for c in exit_criteria[:-1]].count("sprint-branch") == 0
    assert [c.type for c in exit_criteria[-4:-1]] == ["review", "review", "review"]
