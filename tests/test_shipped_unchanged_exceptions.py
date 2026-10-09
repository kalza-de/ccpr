"""The shipped phases that legitimately write a path the gate's default
`unchanged` check protects declare it in `may_change`, or their gate fails.

What each phase writes is decided by its step documents; these tests pin the
declarations that follow from them, and the inheritance by step reference that
the engine does not do for us.
"""

from ccpr.paths import data_root
from pathlib import Path

import pytest

from ccpr.schema.document import load_markdown_document
from ccpr.schema.phase import PhaseManifest, split_step_reference

REPO_ROOT = Path(__file__).resolve().parent.parent

CONFIG = "ccpr.config.yml"
CONSTITUTION = ".claude/rules/constitution.md"
RULES = ".claude/rules/**"


@pytest.fixture(scope="module")
def shipped_manifests():
    manifests = {}
    for path in sorted((data_root() / "phases").glob("*/manifest.md")):
        result = load_markdown_document(path, PhaseManifest)
        assert result.ok, path
        manifests[result.document.id] = result.document
    return manifests


@pytest.mark.parametrize(
    ("phase", "expected"),
    [
        ("setup", {CONFIG, CONSTITUTION}),
        ("retro", {RULES}),
        ("inbox-sight", {RULES}),
        ("p4-planning", {CONFIG, RULES}),
        ("p5-sprint", {RULES}),
        ("p6-qa", {RULES}),
    ],
)
def test_a_phase_that_writes_protected_paths_declares_them(shipped_manifests, phase, expected):
    assert set(shipped_manifests[phase].may_change) == expected


def test_a_phase_that_reuses_a_step_declares_what_the_steps_phase_may_change(shipped_manifests):
    missing = []
    for phase_id, manifest in shipped_manifests.items():
        for step in manifest.steps:
            reference = split_step_reference(step) if isinstance(step, str) else None
            if reference is None:
                continue
            owner = shipped_manifests[reference[0]]
            lacking = set(owner.may_change) - set(manifest.may_change)
            if lacking:
                missing.append(f"{phase_id} uses {step} but does not declare {sorted(lacking)}")

    assert missing == []
