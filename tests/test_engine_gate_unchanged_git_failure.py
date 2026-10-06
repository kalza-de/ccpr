"""A git failure while comparing against the base fails the `unchanged`
and `read-only` criteria closed instead of escaping the gate.
"""

from types import SimpleNamespace

import pytest

from ccpr.engine import gate

from _engine_test_helpers import commit_all, init_repo

UNKNOWN_BASE = "0" * 40


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


@pytest.mark.parametrize("criterion_type", ["unchanged", "read-only"])
def test_unknown_base_gives_an_error_result_not_a_pass(project, criterion_type):
    result = gate._evaluate_unchanged("c", criterion_type, UNKNOWN_BASE, ["."], project)

    assert result.status == "error"
    assert result.type == criterion_type
    assert result.detail


def test_read_only_check_with_an_unusable_baseline_gives_an_error_result(project):
    run_state = SimpleNamespace(
        phase="review", read_only_baseline=SimpleNamespace(phase="review", tree=UNKNOWN_BASE)
    )

    result = gate._evaluate_read_only(run_state, project)

    assert result.status == "error"


def test_default_check_with_an_unusable_base_gives_an_error_result(project):
    run_state = SimpleNamespace(iteration_base=UNKNOWN_BASE)
    entry = SimpleNamespace(manifest=SimpleNamespace(may_change=()))

    result = gate._evaluate_default_unchanged(run_state, entry, project)

    assert result.status == "error"
