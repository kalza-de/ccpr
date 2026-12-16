"""An agent's fenced output format must carry every section name that a
shipped manifest's `sections:` check requires of the report built from it.

The gate matches a heading's whole text, casefolded, so a parenthetical in
the template heading (`### Critical (Must be fixed)`) is a different name
than the manifest's `Critical`.
"""

from ccpr.paths import data_root
import re

import pytest

import yaml
from ccpr.engine import gate
from ccpr.schema.criteria import ArtifactCriterion
from ccpr.schema.frontmatter import extract_frontmatter

PHASES_DIR = data_root() / "phases"
AGENTS_DIR = data_root() / "agents"

_FENCED_MARKDOWN_RE = re.compile(r"```markdown\n(.*?)\n```", re.DOTALL)


def _fenced_block_after(agent_name, anchor):
    """The first ```markdown block that follows the line `anchor` in the agent file."""
    text = (AGENTS_DIR / f"{agent_name}.md").read_text(encoding="utf-8")
    start = text.index(anchor)
    match = _FENCED_MARKDOWN_RE.search(text, start)
    assert match, f"no fenced markdown block after {anchor!r} in {agent_name}"
    return match.group(1) + "\n"


def _manifest_artifact_criteria(team_member=None):
    """(phase, criterion) pairs; with `team_member`, only of phases that have it in their team."""
    for manifest_path in sorted(PHASES_DIR.glob("*/manifest.md")):
        frontmatter = extract_frontmatter(manifest_path.read_text(encoding="utf-8"))
        data = yaml.safe_load(frontmatter.text)
        if team_member is not None and team_member not in data.get("team", []):
            continue
        for criterion in data.get("exit", []):
            if criterion.get("type") == "artifact" and criterion.get("sections"):
                yield manifest_path.parent.name, criterion


def _review_report_criteria():
    # A phase without `code-reviewer` in its team writes its own report, in its own format.
    return [
        pytest.param(criterion, id=f"{phase}:{criterion.get('path', '')}")
        for phase, criterion in _manifest_artifact_criteria("code-reviewer")
        if criterion.get("path", "").startswith(".ccpr-docs/reviews/")
    ]


def _evaluate(tmp_path, report_text, sections):
    (tmp_path / "report.md").write_text(report_text, encoding="utf-8")
    criterion = ArtifactCriterion(type="artifact", path="report.md", sections=list(sections))
    return gate._evaluate_artifact("exit[0]", criterion, tmp_path, None)


def test_review_manifests_are_found():
    assert len(_review_report_criteria()) >= 4


@pytest.mark.parametrize("criterion", _review_report_criteria())
def test_code_reviewer_output_format_satisfies_review_report_sections(tmp_path, criterion):
    report = _fenced_block_after("code-reviewer", "## Output Format")

    result = _evaluate(tmp_path, report, criterion["sections"])

    assert result.status == "pass", result.detail


# The threat-model format is a template for the `Threat Model` part of the
# security document; the other required sections (Authentication,
# Authorization, ...) are written by the step texts, so only the sections
# this template is meant to provide are asserted.
SECURITY_FORMAT_SECTIONS = ["Assets", "Threat Model", "Accepted Risks"]


def test_security_phase_requires_the_sections_the_threat_model_format_provides():
    required = {
        section
        for phase, criterion in _manifest_artifact_criteria()
        if phase == "p3-security"
        for section in criterion["sections"]
    }

    assert set(SECURITY_FORMAT_SECTIONS) <= required


def test_security_master_threat_model_format_provides_its_manifest_sections(tmp_path):
    report = _fenced_block_after("security-master", "### Threat Model")

    result = _evaluate(tmp_path, report, SECURITY_FORMAT_SECTIONS)

    assert result.status == "pass", result.detail
