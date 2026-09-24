"""Tests for `ccpr.engine.readonly`: the git baseline a `read_only`
phase's gate compares against to detect whether anything changed.
"""

from pathlib import Path

import pytest

from ccpr.engine import readonly

from _engine_test_helpers import commit_all, init_repo

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


def test_compute_baseline_returns_head_and_a_status_hash(project):
    baseline = readonly.compute_baseline(project)

    assert len(baseline.head) == 40
    assert isinstance(baseline.status_hash, str) and baseline.status_hash


def test_baseline_unchanged_when_nothing_changes(project):
    baseline = readonly.compute_baseline(project)

    assert readonly.baseline_changed(project, baseline) is False


def test_baseline_changed_by_a_file_outside_ccpr_state(project):
    baseline = readonly.compute_baseline(project)
    (project / "src.py").write_text("print('hi')\n")

    assert readonly.baseline_changed(project, baseline) is True


def test_baseline_unchanged_by_a_file_inside_ccpr_state(project):
    state_dir = project / ".ccpr-state" / "runs"
    state_dir.mkdir(parents=True)
    baseline = readonly.compute_baseline(project)

    (state_dir / "some-run.md").write_text("---\nrun: x\n---\n")

    assert readonly.baseline_changed(project, baseline) is False


def test_baseline_changed_by_a_new_commit(project):
    baseline = readonly.compute_baseline(project)
    (project / "README.md").write_text("project, updated\n")
    commit_all(project, "a commit made during a read-only phase")

    assert readonly.baseline_changed(project, baseline) is True
